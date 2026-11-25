import { StrictMode, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Editor } from './Editor';
import { Library } from './Library';
import { Toasts } from './ui';
import './styles.css';

function App() {
  const [path, setPath] = useState(window.location.pathname);
  useEffect(() => {
    const on = () => setPath(window.location.pathname);
    window.addEventListener('popstate', on);
    return () => window.removeEventListener('popstate', on);
  }, []);
  const m = path.match(/^\/lesson\/([^/]+)/);
  return (
    <>
      {m ? <Editor key={m[1]} id={decodeURIComponent(m[1])} /> : <Library />}
      <Toasts />
    </>
  );
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
