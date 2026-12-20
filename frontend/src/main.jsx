import React from 'react';
import { createRoot } from 'react-dom/client';
import App from './App.jsx';
import Landing from './Landing.jsx';
import './index.css';

function Site() {
  const [planner, setPlanner] = React.useState(location.hash === '#planner');
  React.useEffect(() => {
    function navigate() {
      setPlanner(location.hash === '#planner');
      if (location.hash !== '#faq') window.scrollTo(0, 0);
    }
    window.addEventListener('hashchange', navigate);
    return () => window.removeEventListener('hashchange', navigate);
  }, []);
  return planner ? <App/> : <Landing/>;
}

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <Site />
  </React.StrictMode>
);
