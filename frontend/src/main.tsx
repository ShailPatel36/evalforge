import '@fontsource-variable/atkinson-hyperlegible-next/wght.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter } from 'react-router'
import { App } from './App'
import { routes } from './router'
import './styles.css'

const router = createBrowserRouter(routes, { basename: import.meta.env.BASE_URL.replace(/\/$/, '') })
createRoot(document.getElementById('root')!).render(<StrictMode><App router={router} /></StrictMode>)
