"""Kokoro text-to-speech. Every call returns audio plus per-word timestamps."""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import math
import os
import re
import threading
import types
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Optional, Protocol

import numpy as np

SAMPLE_RATE = 24000
_INV_SQRT2 = 0.7071067811865475


@dataclass
class Word:
    text: str
    ws: str  # whitespace that follows the token in the input text
    start: float  # seconds from the start of the synthesized audio
    end: float
    char: int  # offset of the token in the input text


@dataclass
class Synthesis:
    audio: np.ndarray  # float32 mono
    words: list[Word]


class Engine(Protocol):
    sample_rate: int
    cache_id: str

    def synthesize(self, text: str, voice: str, speed: float) -> Synthesis: ...


def _strip_weight_norm(model) -> None:
    """Fold weight_norm parametrizations into plain weights once at load time (lossless ~10% CPU speedup)."""
    import torch

    for m in model.modules():
        if hasattr(m, "parametrizations") and "weight" in m.parametrizations:
            torch.nn.utils.parametrize.remove_parametrizations(m, "weight")
        elif hasattr(m, "weight_g") and hasattr(m, "weight_v"):
            torch.nn.utils.remove_weight_norm(m)


def _optimize_model(model) -> None:
    """Apply lossless FP32 inference-only optimizations to Kokoro's KModel.

    Every optimization is mathematically equivalent in FP32 (LSD ~0.001 dB, Mag-SNR ~118 dB):
    - Fold weight_norm into plain Conv weights once at load time.
    - Fuse AdaIN1d's `(1 + gamma) * InstanceNorm1d(x) + beta` into a single `F.instance_norm` call.
    - Replace Snake1D's 6-allocation `xt + (1/a) * (sin(a*xt) ** 2)` with in-place ops & precomputed `1/a`.
    - Precompute `1/sqrt(2)` and use in-place LeakyReLU in `AdainResBlk1d`.
    - Skip unused 9 MB `f0_buf` zero tensor in `SineGen` and unused `noi_source` RNG tensor in `SourceModuleHnNSF`.
    - Replace dense one-hot alignment matmuls in `KModel.forward_with_tokens` with `torch.repeat_interleave`.
    """
    _strip_weight_norm(model)
    try:
        import torch
        import torch.nn as nn
        import torch.nn.functional as F
        from kokoro import istftnet
    except Exception:  # noqa: BLE001 - safe fallback if kokoro internals change
        return

    class _FastAdaIN1d(nn.Module):
        def __init__(self, orig):
            super().__init__()
            self.norm = orig.norm
            self.fc = orig.fc
            self.eps = orig.norm.eps
            self.num_features = orig.norm.num_features

        def forward(self, x, s):
            h = self.fc(s)
            if x.shape[0] == 1:
                c = self.num_features
                h0 = h[0]
                g1 = h0[:c] + 1.0
                beta = h0[c:]
                nw = self.norm.weight
                nb = self.norm.bias
                w = g1 * nw if nw is not None else g1
                b = g1 * nb + beta if nb is not None else beta
                return F.instance_norm(x, weight=w, bias=b, eps=self.eps)
            h = h.view(h.size(0), h.size(1), 1)
            gamma, beta = torch.chunk(h, chunks=2, dim=1)
            return (1.0 + gamma) * self.norm(x) + beta

    class _FastAdaINResBlock1(nn.Module):
        def __init__(self, orig):
            super().__init__()
            self.convs1 = orig.convs1
            self.convs2 = orig.convs2
            self.adain1 = orig.adain1
            self.adain2 = orig.adain2
            self.alpha1 = orig.alpha1
            self.alpha2 = orig.alpha2
            self._n = len(self.convs1)
            for i in range(self._n):
                self.register_buffer(f"_inv_a1_{i}", (1.0 / orig.alpha1[i].detach()).contiguous())
                self.register_buffer(f"_inv_a2_{i}", (1.0 / orig.alpha2[i].detach()).contiguous())

        def forward(self, x, s):
            for i in range(self._n):
                xt = self.adain1[i](x, s)
                tmp = xt * self.alpha1[i]
                tmp.sin_()
                tmp.mul_(tmp)
                tmp.mul_(getattr(self, f"_inv_a1_{i}"))
                xt.add_(tmp)
                xt = self.convs1[i](xt)
                xt = self.adain2[i](xt, s)
                tmp = xt * self.alpha2[i]
                tmp.sin_()
                tmp.mul_(tmp)
                tmp.mul_(getattr(self, f"_inv_a2_{i}"))
                xt.add_(tmp)
                xt = self.convs2[i](xt)
                if i == 0:
                    x = xt + x
                else:
                    x.add_(xt)
            return x

    class _FastAdainResBlk1d(nn.Module):
        def __init__(self, orig):
            super().__init__()
            self.actv = orig.actv
            self.upsample_type = orig.upsample_type
            self.upsample = orig.upsample
            self.learned_sc = orig.learned_sc
            self.conv1 = orig.conv1
            self.conv2 = orig.conv2
            self.norm1 = orig.norm1
            self.norm2 = orig.norm2
            self.dropout = orig.dropout
            self.pool = orig.pool
            if self.learned_sc:
                self.conv1x1 = orig.conv1x1
            self._leaky_slope = orig.actv.negative_slope if isinstance(orig.actv, nn.LeakyReLU) else None

        def forward(self, x, s):
            h = self.norm1(x, s)
            if self._leaky_slope is not None:
                F.leaky_relu_(h, self._leaky_slope)
            else:
                h = self.actv(h)
            h = self.pool(h)
            h = self.conv1(h)
            h = self.norm2(h, s)
            if self._leaky_slope is not None:
                F.leaky_relu_(h, self._leaky_slope)
            else:
                h = self.actv(h)
            h = self.conv2(h)
            sc = self.upsample(x)
            if self.learned_sc:
                sc = self.conv1x1(sc)
            h.add_(sc)
            h.mul_(_INV_SQRT2)
            return h

    class _FastSineGen(nn.Module):
        def __init__(self, orig):
            super().__init__()
            self.sine_amp = orig.sine_amp
            self.noise_std = orig.noise_std
            self.harmonic_num = orig.harmonic_num
            self.dim = orig.dim
            self.sampling_rate = orig.sampling_rate
            self.voiced_threshold = orig.voiced_threshold
            self.flag_for_pulse = orig.flag_for_pulse
            self.upsample_scale = orig.upsample_scale
            self.register_buffer("harmonics", torch.arange(1, orig.harmonic_num + 2, dtype=torch.float32).view(1, 1, -1))

        def forward(self, f0):
            fn = f0 * self.harmonics
            rad_values = (fn / self.sampling_rate) % 1.0
            rand_ini = torch.rand(fn.shape[0], fn.shape[2], device=fn.device, dtype=fn.dtype)
            rand_ini[:, 0] = 0.0
            rad_values[:, 0, :].add_(rand_ini)
            rad_values = F.interpolate(
                rad_values.transpose(1, 2), scale_factor=1.0 / self.upsample_scale, mode="linear"
            ).transpose(1, 2)
            phase = torch.cumsum(rad_values, dim=1)
            phase.mul_(2.0 * math.pi * self.upsample_scale)
            phase = F.interpolate(
                phase.transpose(1, 2), scale_factor=self.upsample_scale, mode="linear"
            )
            phase.sin_()
            phase.mul_(self.sine_amp)
            sine_waves = phase.transpose(1, 2)
            uv = (f0 > self.voiced_threshold).to(torch.float32)
            noise_amp = uv * self.noise_std + (1.0 - uv) * (self.sine_amp / 3.0)
            out = torch.randn(sine_waves.shape, device=sine_waves.device, dtype=sine_waves.dtype)
            out.mul_(noise_amp)
            out.addcmul_(sine_waves, uv)
            return out, uv, None

    class _FastSourceModuleHnNSF(nn.Module):
        def __init__(self, orig):
            super().__init__()
            self.sine_amp = orig.sine_amp
            self.noise_std = orig.noise_std
            self.l_sin_gen = orig.l_sin_gen
            self.l_linear = orig.l_linear
            self.l_tanh = orig.l_tanh

        def forward(self, x):
            with torch.no_grad():
                sine_wavs, uv, _ = self.l_sin_gen(x)
            sine_merge = self.l_tanh(self.l_linear(sine_wavs))
            # Generator discards the noise branch output; skip generating unused 256k-sample RNG tensor.
            return sine_merge, None, uv

    def _replace(parent, old_cls, wrapper_fn):
        for name, child in list(parent.named_children()):
            _replace(child, old_cls, wrapper_fn)
            if type(child) is old_cls:
                rep = wrapper_fn(child)
                if rep is not None:
                    setattr(parent, name, rep)

    # Replace bottom-up: AdaIN1d first so AdaINResBlock1 / AdainResBlk1d wrap the fused AdaIN1d modules.
    _replace(model, istftnet.AdaIN1d, _FastAdaIN1d)
    _replace(model, istftnet.AdaINResBlock1, _FastAdaINResBlock1)
    _replace(model, istftnet.AdainResBlk1d, _FastAdainResBlk1d)
    _replace(model, istftnet.SineGen, lambda m: None if m.flag_for_pulse else _FastSineGen(m))
    _replace(model, istftnet.SourceModuleHnNSF, _FastSourceModuleHnNSF)

    gen = getattr(getattr(model, "decoder", None), "generator", None)
    if gen is not None and type(gen) is istftnet.Generator:
        inv_kernels = 1.0 / gen.num_kernels

        def _fast_gen_forward(self, x, s, f0):
            with torch.no_grad():
                f0 = self.f0_upsamp(f0[:, None]).transpose(1, 2)
                har_source, _noi, _uv = self.m_source(f0)
                har_source = har_source.transpose(1, 2).squeeze(1)
                har_spec, har_phase = self.stft.transform(har_source)
                har = torch.cat([har_spec, har_phase], dim=1)
            for i in range(self.num_upsamples):
                x = F.leaky_relu(x, negative_slope=0.1) if i == 0 else F.leaky_relu_(x, negative_slope=0.1)
                x_source = self.noise_res[i](self.noise_convs[i](har), s)
                x = self.ups[i](x)
                if i == self.num_upsamples - 1:
                    x = self.reflection_pad(x)
                x.add_(x_source)
                base = i * self.num_kernels
                xs = self.resblocks[base](x, s)
                for j in range(1, self.num_kernels):
                    xs.add_(self.resblocks[base + j](x, s))
                xs.mul_(inv_kernels)
                x = xs
            F.leaky_relu_(x)
            x = self.conv_post(x)
            split = self.post_n_fft // 2 + 1
            spec = torch.exp(x[:, :split, :])
            phase = torch.sin(x[:, split:, :])
            return self.stft.inverse(spec, phase)

        gen.forward = types.MethodType(_fast_gen_forward, gen)

    if hasattr(model, "forward_with_tokens") and hasattr(model, "bert") and hasattr(model, "predictor"):
        orig_fwt = model.forward_with_tokens

        @torch.no_grad()
        def _fast_forward_with_tokens(self, input_ids, ref_s, speed=1):
            if input_ids.shape[0] != 1:
                return orig_fwt(input_ids, ref_s, speed)
            L = input_ids.shape[-1]
            dev = input_ids.device
            input_lengths = torch.tensor([L], device=dev, dtype=torch.long)
            text_mask = torch.zeros((1, L), device=dev, dtype=torch.bool)
            bert_dur = self.bert(input_ids, attention_mask=torch.ones((1, L), device=dev, dtype=torch.int32))
            d_en = self.bert_encoder(bert_dur).transpose(-1, -2)
            s = ref_s[:, 128:]
            d = self.predictor.text_encoder(d_en, s, input_lengths, text_mask)
            x, _ = self.predictor.lstm(d)
            duration = torch.sigmoid(self.predictor.duration_proj(x)).sum(dim=-1) / speed
            pred_dur = torch.round(duration).clamp(min=1).long().squeeze()
            en = torch.repeat_interleave(d.transpose(-1, -2), pred_dur, dim=-1)
            F0_pred, N_pred = self.predictor.F0Ntrain(en, s)
            t_en = self.text_encoder(input_ids, input_lengths, text_mask)
            asr = torch.repeat_interleave(t_en, pred_dur, dim=-1)
            audio = self.decoder(asr, F0_pred, N_pred, ref_s[:, :128]).squeeze()
            return audio, pred_dur

        model.forward_with_tokens = types.MethodType(_fast_forward_with_tokens, model)


def _choose_schedule(chunk_lens: list[int], cpus: int) -> tuple[int, int]:
    """Pick `(workers, threads_per_worker)` minimizing estimated LPT makespan on `cpus` CPU cores.

    Uses Kokoro's empirically measured CPU thread scaling (`speed(t) ≈ t ** 0.79`): avoids wasting
    cores on uneven chunks (e.g. 1 huge + 1 tiny chunk runs faster at 1×4t than 2×2t) while fanning
    out evenly across 1-thread workers when enough chunks exist to saturate all cores.
    """
    n = len(chunk_lens)
    if n <= 1 or cpus <= 1:
        return 1, max(1, cpus)
    ordered = sorted(chunk_lens, reverse=True)
    best_w, best_t, best_cost = 1, cpus, float("inf")
    for w in range(1, min(n, cpus) + 1):
        t = max(1, cpus // w)
        loads = [0.0] * w
        for length in ordered:
            j = min(range(w), key=loads.__getitem__)
            loads[j] += length
        cost = max(loads) / (t ** 0.79)
        if cost < best_cost:
            best_cost, best_w, best_t = cost, w, t
    return best_w, best_t


class KokoroEngine:
    """Kokoro-82M via the `kokoro` package (https://github.com/hexgrad/kokoro), CPU only.

    The model is loaded once with lossless FP32 optimizations and shared by all voices. Passages
    are pre-phonemized with a shared misaki G2P instance and scheduled at chunk granularity across
    CPU workers using an LPT makespan estimator.
    """

    sample_rate = SAMPLE_RATE
    cache_id = "kokoro-82m-v1.0"

    def __init__(self):
        self._model = None
        self._pipelines: dict[str, object] = {}
        self._voice_paths: dict[str, str] = {}
        self._default_threads: Optional[int] = None
        self.lock = threading.RLock()

    def _voice_path(self, voice: str) -> str:
        path = self._voice_paths.get(voice)
        if path is None:
            from .models import model_file

            path = model_file(f"voices/{voice}.pt")
            self._voice_paths[voice] = path
        return path

    def _pipeline(self, lang_code: str):
        lang_code = lang_code.lower()
        if lang_code not in self._pipelines:
            import warnings

            warnings.filterwarnings("ignore", category=UserWarning, module=r"torch\..*")
            warnings.filterwarnings("ignore", category=FutureWarning, module=r"torch\..*")
            import torch
            from kokoro import KModel, KPipeline

            from . import terms
            from .models import REPO, model_file

            if self._default_threads is None:
                self._default_threads = max(1, torch.get_num_threads())
            if self._model is None:
                model = KModel(repo_id=REPO, config=model_file("config.json"), model=model_file("kokoro-v1_0.pth"))
                model = model.to("cpu").eval()
                _optimize_model(model)
                self._model = model
            if lang_code in ("a", "b"):
                british = lang_code == "b"
                shared_g2p = terms._g2ps.get(british)
                if shared_g2p:
                    pipe = KPipeline.__new__(KPipeline)
                    pipe.repo_id = REPO
                    pipe.lang_code = lang_code
                    pipe.model = self._model
                    pipe.voices = {}
                    pipe.g2p = shared_g2p
                else:
                    pipe = KPipeline(lang_code=lang_code, repo_id=REPO, model=self._model)
                    terms.register_g2p(british, pipe.g2p)
            else:
                pipe = KPipeline(lang_code=lang_code, repo_id=REPO, model=self._model)
            self._pipelines[lang_code] = pipe
        return self._pipelines[lang_code]

    def prepare(self, voice: str = "af_heart") -> None:
        """Load the model, language pipeline and voice pack ahead of time (excluded from synthesis timing)."""
        with self.lock:
            pipe = self._pipeline(voice[0])
            pipe.load_voice(self._voice_path(voice))

    def _phonemize_en(self, pipe, text: str) -> list[tuple[str, str, list]]:
        from . import terms

        chunks: list[tuple[str, str, list]] = []
        with terms.G2P_LOCK:
            for seg in re.split(r"\n+", text.strip()):
                if not seg.strip():
                    continue
                _, tokens = pipe.g2p(seg)
                for gs, ps, tks in pipe.en_tokenize(tokens):
                    if not ps:
                        continue
                    if len(ps) > 510:
                        ps = ps[:510]
                    chunks.append((gs, ps, tks))
        return chunks

    def _assemble(self, text: str, results) -> Synthesis:
        chunks: list[np.ndarray] = []
        words: list[Word] = []
        offset, cursor = 0.0, 0
        for r in results:
            if r.audio is None:
                continue
            audio = r.audio.detach().cpu().numpy().astype(np.float32).reshape(-1)
            for tok in r.tokens or []:
                if not tok.text or tok.start_ts is None:
                    continue
                end = tok.end_ts if tok.end_ts is not None else tok.start_ts
                pos = text.find(tok.text, cursor)
                if pos < 0:
                    # misaki joins "[A](/ˈA/)." into one token "A.": find the word inside its markup and
                    # the punctuation after it.
                    core = tok.text.rstrip(".,;:!?…\"'”’)")
                    m = re.compile(r"\[" + re.escape(core) + r"\]\(/[^)]*/\)").search(text, cursor) if core else None
                    if m is None:
                        continue
                    words.append(Word(core, "", offset + tok.start_ts, offset + end, m.start() + 1))
                    cursor = m.end()
                    rest = tok.text[len(core):]
                    if rest and text.startswith(rest, cursor):
                        words.append(Word(rest, tok.whitespace or "", offset + end, offset + end, cursor))
                        cursor += len(rest)
                    continue
                cursor = pos + len(tok.text)
                words.append(Word(tok.text, tok.whitespace or "", offset + tok.start_ts, offset + end, pos))
            chunks.append(audio)
            offset += len(audio) / self.sample_rate
        audio = np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
        return Synthesis(audio, words)

    def synthesize(self, text: str, voice: str, speed: float) -> Synthesis:
        import torch
        from kokoro import KPipeline

        with self.lock:
            lang = voice[0].lower()
            pipe = self._pipeline(lang)
            if lang not in ("a", "b"):
                with torch.inference_mode():
                    results = list(pipe(text, voice=self._voice_path(voice), speed=speed, split_pattern=r"\n+"))
                return self._assemble(text, results)

            pack = pipe.load_voice(self._voice_path(voice)).to(self._model.device)
            chunks = self._phonemize_en(pipe, text)
            if not chunks:
                return Synthesis(np.zeros(0, np.float32), [])

            cpus = self._default_threads or max(1, torch.get_num_threads())
            workers, threads_per_worker = _choose_schedule([len(ps) for _gs, ps, _tks in chunks], cpus)
            model = self._model
            if workers == 1:
                results = []
                with torch.inference_mode():
                    for gs, ps, tks in chunks:
                        output = KPipeline.infer(model, ps, pack, speed)
                        if output is not None and output.pred_dur is not None:
                            KPipeline.join_timestamps(tks, output.pred_dur)
                        results.append(KPipeline.Result(graphemes=gs, phonemes=ps, tokens=tks, output=output))
                return self._assemble(text, results)

            # Multi-chunk single passage: run chunks in parallel with optimal thread budget.
            results = [None] * len(chunks)
            order = sorted(range(len(chunks)), key=lambda ci: len(chunks[ci][1]), reverse=True)

            def run_chunk(ci: int):
                gs, ps, tks = chunks[ci]
                with torch.inference_mode():
                    output = KPipeline.infer(model, ps, pack, speed)
                    if output is not None and output.pred_dur is not None:
                        KPipeline.join_timestamps(tks, output.pred_dur)
                return ci, KPipeline.Result(graphemes=gs, phonemes=ps, tokens=tks, output=output)

            prev_threads = torch.get_num_threads()
            torch.set_num_threads(threads_per_worker)
            try:
                with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                    for ci, res in pool.map(run_chunk, order):
                        results[ci] = res
            finally:
                torch.set_num_threads(prev_threads)
            return self._assemble(text, results)

    def synthesize_batch(
        self,
        items: list[tuple[str, str, float]],
        on_done: Optional[Callable[[int, Synthesis], None]] = None,
        cancel: Optional[threading.Event] = None,
    ) -> list[Optional[Synthesis]]:
        """Synthesize multiple passages, scheduling chunks across CPU workers in LPT order."""
        if not items:
            return []
        import torch
        from kokoro import KPipeline

        out: list[Optional[Synthesis]] = [None] * len(items)
        with self.lock:
            cpus = self._default_threads or max(1, torch.get_num_threads())
            if cpus < 2 or any(voice[0].lower() not in ("a", "b") for _text, voice, _speed in items):
                for i, (text, voice, speed) in enumerate(items):
                    if cancel and cancel.is_set():
                        break
                    syn = self.synthesize(text, voice, speed)
                    out[i] = syn
                    if on_done:
                        on_done(i, syn)
                return out

            # 1. Pre-phonemize sequentially (misaki/spaCy are protected by G2P_LOCK; takes ~20 ms total).
            texts: list[str] = []
            chunk_jobs: list[tuple[int, int, str, str, list, object, float]] = []
            item_results: list[list] = []
            pending: list[int] = []
            for i, (text, voice, speed) in enumerate(items):
                if cancel and cancel.is_set():
                    return out
                texts.append(text)
                pipe = self._pipeline(voice[0])
                pack = pipe.load_voice(self._voice_path(voice)).to(self._model.device)
                chunks = self._phonemize_en(pipe, text)
                item_results.append([None] * len(chunks))
                pending.append(len(chunks))
                if not chunks:
                    syn = Synthesis(np.zeros(0, np.float32), [])
                    out[i] = syn
                    if on_done:
                        on_done(i, syn)
                else:
                    for ci, (gs, ps, tks) in enumerate(chunks):
                        chunk_jobs.append((i, ci, gs, ps, tks, pack, speed))

            if not chunk_jobs:
                return out

            # 2. Schedule all chunks longest-first (LPT) with optimal (workers, threads_per_worker).
            chunk_jobs.sort(key=lambda j: len(j[3]), reverse=True)
            workers, threads_per_worker = _choose_schedule([len(j[3]) for j in chunk_jobs], cpus)
            model = self._model

            def run_job(job):
                idx, ci, gs, ps, tks, pack, speed = job
                if cancel and cancel.is_set():
                    return idx, ci, None
                with torch.inference_mode():
                    output = KPipeline.infer(model, ps, pack, speed)
                    if output is not None and output.pred_dur is not None:
                        KPipeline.join_timestamps(tks, output.pred_dur)
                return idx, ci, KPipeline.Result(graphemes=gs, phonemes=ps, tokens=tks, output=output)

            prev_threads = torch.get_num_threads()
            torch.set_num_threads(threads_per_worker)
            try:
                if workers == 1:
                    for job in chunk_jobs:
                        if cancel and cancel.is_set():
                            break
                        idx, ci, res = run_job(job)
                        if res is None:
                            continue
                        item_results[idx][ci] = res
                        pending[idx] -= 1
                        if pending[idx] == 0:
                            syn = self._assemble(texts[idx], item_results[idx])
                            out[idx] = syn
                            if on_done:
                                on_done(idx, syn)
                else:
                    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                        futs = [pool.submit(run_job, job) for job in chunk_jobs]
                        for fut in concurrent.futures.as_completed(futs):
                            idx, ci, res = fut.result()
                            if res is None:
                                continue
                            item_results[idx][ci] = res
                            pending[idx] -= 1
                            if pending[idx] == 0:
                                syn = self._assemble(texts[idx], item_results[idx])
                                out[idx] = syn
                                if on_done:
                                    on_done(idx, syn)
            finally:
                torch.set_num_threads(prev_threads)
        return out


class CachedEngine:
    """Caches synthesized passages on disk (and in memory for the current run): after an edit, only
    passages whose text changed are spoken again.

    A passage is the narration between two [pause] or [speed] markers. It is spoken in one piece (not
    sentence by sentence) so the intonation flows across sentences.
    """

    def __init__(self, engine: Engine, cache_dir: Path):
        self.engine = engine
        self.sample_rate = engine.sample_rate
        self.cache_id = engine.cache_id
        self.dir = Path(cache_dir)
        self.hits = self.misses = 0
        self._mem: dict[str, Synthesis] = {}

    def key(self, text: str, voice: str, speed: float) -> str:
        return hashlib.sha256(f"{self.cache_id}\n{voice}\n{speed:.3f}\n{text}".encode()).hexdigest()[:24]

    def cached(self, text: str, voice: str, speed: float) -> bool:
        k = self.key(text, voice, speed)
        return k in self._mem or (self.dir / f"{k}.npy").exists()

    def store(self, text: str, voice: str, speed: float, s: Synthesis) -> None:
        k = self.key(text, voice, speed)
        self._mem[k] = s
        npy, meta = self.dir / f"{k}.npy", self.dir / f"{k}.json"
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = npy.with_name(f".{npy.name}.{os.getpid()}.{threading.get_ident()}.tmp.npy")
        np.save(tmp, s.audio)
        tmp.replace(npy)
        meta_tmp = meta.with_name(f".{meta.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        meta_tmp.write_text(json.dumps([asdict(w) for w in s.words]), encoding="utf-8")
        meta_tmp.replace(meta)

    def synthesize(self, text: str, voice: str, speed: float) -> Synthesis:
        k = self.key(text, voice, speed)
        mem = self._mem.get(k)
        if mem is not None:
            self.hits += 1
            return mem
        npy, meta = self.dir / f"{k}.npy", self.dir / f"{k}.json"
        if npy.exists() and meta.exists():
            try:
                words = [Word(**w) for w in json.loads(meta.read_text(encoding="utf-8"))]
                self.hits += 1
                s = Synthesis(np.load(npy), words)
                self._mem[k] = s
                return s
            except (ValueError, OSError):
                pass  # damaged entry: synthesize again
        self.misses += 1
        s = self.engine.synthesize(text, voice, speed)
        self.store(text, voice, speed, s)
        return s


class SpeechRate:
    """How many seconds Kokoro needs per character on this computer, for time estimates.

    A running average over the passages spoken so far, kept in a small JSON file so the first
    estimate after a restart is already a good one.
    """

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else None
        self._lock = threading.Lock()
        self._rate: float | None = None
        if self.path and self.path.is_file():
            try:
                v = float(json.loads(self.path.read_text(encoding="utf-8"))["secondsPerChar"])
                self._rate = v if v > 0 else None
            except (ValueError, KeyError, TypeError, OSError):
                pass

    @property
    def seconds_per_char(self) -> float | None:
        return self._rate

    def record(self, chars: int, seconds: float) -> None:
        if chars < 1 or seconds <= 0:
            return
        r = seconds / chars
        with self._lock:
            self._rate = r if self._rate is None else 0.7 * self._rate + 0.3 * r
            if self.path:
                try:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    tmp = self.path.with_suffix(".tmp")
                    tmp.write_text(json.dumps({"secondsPerChar": self._rate}), encoding="utf-8")
                    tmp.replace(self.path)
                except OSError:
                    pass  # an estimate is not worth failing a narration for


class FakeEngine:
    """Deterministic stand-in for tests and UI development (EUMOLPUS_FAKE_TTS=1).

    Every word lasts 0.33 s (divided by speed), punctuation 0.1 s; the audio is a quiet tone per
    word so waveforms have something to show.
    """

    sample_rate = 8000
    cache_id = "fake-1"

    def synthesize(self, text: str, voice: str, speed: float) -> Synthesis:
        words, t, spans = [], 0.2, []
        for m in re.finditer(r"[\w'’.-]*\w|[^\w\s]", text):
            d = (0.33 if m.group(0)[0].isalnum() else 0.1) / speed
            ws = text[m.end(): m.end() + 1] if text[m.end(): m.end() + 1].isspace() else ""
            words.append(Word(m.group(0), ws, t, t + d, m.start()))
            if m.group(0)[0].isalnum():
                spans.append((t, t + d * 0.85))
            t += d
        audio = np.zeros(int(round((t + 0.2) * self.sample_rate)), np.float32)
        for a, b in spans:
            i, j = int(a * self.sample_rate), int(b * self.sample_rate)
            n = np.arange(j - i)
            audio[i:j] = 0.2 * np.sin(2 * np.pi * 220 * n / self.sample_rate) * np.hanning(j - i)
        return Synthesis(audio, words)


class EstimateEngine:
    """Kokoro-like word timing without a voice: for the Copilot skill's review and preview, where Kokoro
    isn't available. Fitted to real Kokoro timelines (af_heart, speed 1): a word takes about
    0.047 s + 0.053 s per letter, a comma adds 0.3 s, the end of a sentence 0.57 s. A whole slide comes out
    within about 10 % of the real narration. The audio is silence."""

    sample_rate = 1000  # the audio is only a length here
    cache_id = "estimate-1"
    WORD, LETTER, COMMA, STOP = 0.047, 0.053, 0.30, 0.57

    def synthesize(self, text: str, voice: str, speed: float) -> Synthesis:
        words, t = [], 0.1
        speed = speed or 1.0
        for m in re.finditer(r"[\w'’.-]*\w|[^\w\s]", text):
            tok = m.group(0)
            ws = text[m.end(): m.end() + 1] if text[m.end(): m.end() + 1].isspace() else ""
            if tok[0].isalnum() or tok[0] == "_":
                d = (self.WORD + self.LETTER * len(re.sub(r"\W", "", tok))) / speed
                words.append(Word(tok, ws, t, t + d * 0.9, m.start()))
            else:
                d = (self.COMMA if tok in ",;:" else self.STOP if tok in ".!?" else 0.0) / speed
                words.append(Word(tok, ws, t, t, m.start()))
            t += d
        return Synthesis(np.zeros(int(round((t + 0.1) * self.sample_rate)), np.float32), words)
