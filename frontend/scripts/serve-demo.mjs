/** Serves dist-demo the way GitHub Pages does: plain files under /evalforge/, and 404.html for any other address. */
import { readFile } from 'node:fs/promises'
import { createServer } from 'node:http'
import { extname, join, normalize, sep } from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'

const ROOT = fileURLToPath(new URL('../dist-demo', import.meta.url))
const BASE = '/evalforge/'
const PORT = Number(process.env.PORT ?? 8023)
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.woff2': 'font/woff2' }

createServer(async (request, response) => {
  const path = decodeURIComponent(new URL(request.url, 'http://localhost').pathname)
  const file = normalize(join(ROOT, path.startsWith(BASE) ? path.slice(BASE.length) || 'index.html' : '404.html'))
  const send = async (name, status) => {
    const body = await readFile(name)
    response.writeHead(status, { 'Content-Type': TYPES[extname(name)] ?? 'application/octet-stream' }).end(body)
  }
  try {
    if (!file.startsWith(ROOT + sep)) throw new Error('outside')
    await send(file, 200)
  } catch {
    await send(join(ROOT, '404.html'), 404)
  }
}).listen(PORT, '127.0.0.1', () => console.log(`Demo: http://127.0.0.1:${PORT}${BASE}`))
