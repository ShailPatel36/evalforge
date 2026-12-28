import { readFileSync } from 'node:fs'

const css = readFileSync('src/styles.css', 'utf8')
const colours = (name: string) => css.match(new RegExp(`--${name}: light-dark\\((#\\w{6}), (#\\w{6})\\)`))!.slice(1)
const brightness = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!
}
const contrast = (a: string, b: string) => {
  const [low, high] = [brightness(a), brightness(b)].sort((x, y) => x - y)
  return (high! + 0.05) / (low! + 0.05)
}

// The accessibility scan in e2e/ cannot judge text on a pattern, so the "Simulated" tag is checked here.
test.each([['light', 0], ['dark', 1]])('the hatched "Simulated" tag is readable in the %s theme', (_, theme) => {
  for (const behind of ['hatch', 'surface', 'ground'])
    expect(contrast(colours('ink')[theme]!, colours(behind)[theme]!)).toBeGreaterThanOrEqual(4.5)
})
