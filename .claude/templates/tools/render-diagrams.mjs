#!/usr/bin/env node
// Rende i diagrammi Mermaid (.mmd) in .svg riusando il browser gia installato
// (Edge o Chrome), senza scaricare il Chromium di Puppeteer.
//
// Uso:
//   node tools/render-diagrams.mjs                 # rende .claude/context/diagrams/*.mmd
//   node tools/render-diagrams.mjs <cartella>      # rende <cartella>/*.mmd
//   node tools/render-diagrams.mjs <cartella> --config <tema.json> --sfondo transparent
//
// --config passa a mermaid-cli un file di configurazione (tema, colori, carattere), --sfondo
// il colore di fondo dell'SVG. Li usa documento-genera.py, che rende i blocchi Mermaid di un
// documento dentro la pagina (ADR-124 di un progetto istanziato, 2026-12-15).
//
// Prerequisiti: Node e, su Windows, chrome-headless-shell di Playwright; in sua
// assenza un browser Chromium-based di sistema (Edge o Chrome), con il rischio di
// blocco dell'account descritto sopra findHeadlessShell.
// La prima esecuzione scarica via npx i soli script di mermaid-cli (pochi MB),
// mai un browser: il download del Chromium e disattivato e si usa quello locale.
//
// Override manuale del browser, se l'autorilevamento fallisce:
//   PUPPETEER_EXECUTABLE_PATH="/percorso/al/browser" node tools/render-diagrams.mjs

import { existsSync, readdirSync, writeFileSync, mkdtempSync } from 'node:fs'
import { spawnSync } from 'node:child_process'
import { tmpdir } from 'node:os'
import { join, dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = dirname(fileURLToPath(import.meta.url))
const repoRoot = resolve(__dirname, '..')
const argomenti = process.argv.slice(2)
function opzione (nome) {
  const i = argomenti.indexOf(nome)
  if (i < 0) return undefined
  const valore = argomenti[i + 1]
  if (valore === undefined || valore.startsWith('--')) {
    console.error(`Manca il valore di ${nome}`)
    process.exit(1)
  }
  argomenti.splice(i, 2)
  return valore
}
const configMermaid = opzione('--config')
const sfondo = opzione('--sfondo')
if (configMermaid && !existsSync(configMermaid)) {
  console.error(`File di configurazione inesistente: ${configMermaid}`)
  process.exit(1)
}
const diagramsDir = resolve(argomenti[0] ?? join(repoRoot, '.claude', 'context', 'diagrams'))

// Su Windows si preferisce chrome-headless-shell di Playwright, se installato
// (npx playwright install chromium-headless-shell). msedge.exe e chrome.exe, a ogni
// avvio su un profilo nuovo, provano un accesso a Windows con password vuota: ogni
// diagramma conta come un tentativo fallito e sei di fila bloccano l'account per i
// minuti della policy di blocco (diagnosi del 2026-12-02, regola browser-senza-finestra).
function findHeadlessShell () {
  if (process.platform !== 'win32') return undefined
  const root = join(process.env['LOCALAPPDATA'] || '', 'ms-playwright')
  if (!existsSync(root)) return undefined
  const found = readdirSync(root)
    .filter((d) => /^chromium_headless_shell-\d+$/.test(d))
    .sort((a, b) => Number(a.split('-')[1]) - Number(b.split('-')[1]))
    .map((d) => join(root, d, 'chrome-headless-shell-win64', 'chrome-headless-shell.exe'))
    .filter((p) => existsSync(p))
  return found[found.length - 1]
}

function findBrowser () {
  const fromEnv = process.env.PUPPETEER_EXECUTABLE_PATH || process.env.CHROME_PATH
  if (fromEnv && existsSync(fromEnv)) return fromEnv
  const shell = findHeadlessShell()
  if (shell) return shell
  const pf = process.env['ProgramFiles'] || 'C:/Program Files'
  const pf86 = process.env['ProgramFiles(x86)'] || 'C:/Program Files (x86)'
  const local = process.env['LOCALAPPDATA'] || ''
  const candidates = process.platform === 'win32'
    ? [
        `${pf}/Microsoft/Edge/Application/msedge.exe`,
        `${pf86}/Microsoft/Edge/Application/msedge.exe`,
        `${pf}/Google/Chrome/Application/chrome.exe`,
        `${pf86}/Google/Chrome/Application/chrome.exe`,
        `${local}/Google/Chrome/Application/chrome.exe`
      ]
    : process.platform === 'darwin'
      ? [
          '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
          '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge'
        ]
      : [
          '/usr/bin/google-chrome',
          '/usr/bin/chromium',
          '/usr/bin/chromium-browser',
          '/usr/bin/microsoft-edge'
        ]
  return candidates.find((p) => existsSync(p))
}

const browser = findBrowser()
if (!browser) {
  console.error('Nessun browser Chromium-based trovato. Imposta PUPPETEER_EXECUTABLE_PATH al percorso di Edge o Chrome.')
  process.exit(1)
}
if (!existsSync(diagramsDir)) {
  console.error(`Cartella diagrammi inesistente: ${diagramsDir}`)
  process.exit(1)
}

const cfgDir = mkdtempSync(join(tmpdir(), 'mmd-'))
const cfgPath = join(cfgDir, 'puppeteer.json')
writeFileSync(cfgPath, JSON.stringify({ executablePath: browser, args: ['--no-sandbox'] }, null, 2))

const sources = readdirSync(diagramsDir).filter((f) => f.endsWith('.mmd'))
if (sources.length === 0) {
  console.error(`Nessun file .mmd in ${diagramsDir}`)
  process.exit(1)
}

console.log(`Browser: ${browser}`)
console.log(`Diagrammi: ${diagramsDir}  (${sources.length} file)\n`)

const env = { ...process.env, PUPPETEER_SKIP_DOWNLOAD: 'true', PUPPETEER_SKIP_CHROMIUM_DOWNLOAD: 'true' }
// Su Windows npx e un .cmd: spawnSync lo rifiuta senza shell, quindi usiamo la
// shell e quotiamo i percorsi (possono contenere spazi).
const useShell = process.platform === 'win32'
const npx = useShell ? 'npx.cmd' : 'npx'
const q = (s) => (useShell ? `"${s}"` : s)
let failed = 0

for (const src of sources) {
  const input = join(diagramsDir, src)
  const output = join(diagramsDir, src.replace(/\.mmd$/, '.svg'))
  const extra = [
    ...(configMermaid ? ['-c', q(resolve(configMermaid))] : []),
    ...(sfondo ? ['-b', q(sfondo)] : [])
  ]
  const r = spawnSync(npx, ['-y', '@mermaid-js/mermaid-cli', '-i', q(input), '-o', q(output), '-p', q(cfgPath), ...extra], {
    env, stdio: ['ignore', 'pipe', 'pipe'], encoding: 'utf8', shell: useShell
  })
  if (r.status === 0 && existsSync(output)) {
    console.log(`  ok   ${src} -> ${src.replace(/\.mmd$/, '.svg')}`)
  } else {
    failed++
    console.error(`  FAIL ${src}`)
    if (r.stderr) console.error(r.stderr.trim().split('\n').slice(-3).map((l) => '       ' + l).join('\n'))
  }
}

console.log(`\nCompletati ${sources.length - failed}/${sources.length}.`)
process.exit(failed ? 1 : 0)
