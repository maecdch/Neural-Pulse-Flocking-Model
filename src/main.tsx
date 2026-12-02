import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App.tsx';
import CourseDemo from './CourseDemo';
import './index.css';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    {new URLSearchParams(window.location.search).has('course') ? <CourseDemo /> : <App />}
  </React.StrictMode>,
);