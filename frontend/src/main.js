import { mount } from 'svelte'
import '@fontsource-variable/inter'
import '@fontsource-variable/bodoni-moda'   // 1.0.0 : l'année en Bodoni de Dater › Scans (signature de Millésime)
import './app.css'
import App from './App.svelte'

export default mount(App, { target: document.getElementById('app') })
