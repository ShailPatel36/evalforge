import { count, ms, percent, points, rate, usd, when } from './format'

test('null is never shown as zero', () => {
  for (const shown of [rate(null, null), ms(null), percent(null), points(null), usd(null), when(null), count(null)])
    expect(shown).toBe('Not available')
  expect(rate(0, 0)).toBe('Not available') // nothing was scored
  expect(rate(0, 20)).toBe('0 of 20')
  expect(percent(0)).toBe('0%')
  expect(usd('0')).toBe('$0.00')
})

test('rounding never turns almost all into all, or a little into nothing', () => {
  expect(percent(1)).toBe('100%')
  expect(percent(0.9999)).toBe('99.9%')
  expect(percent(0.0001)).toBe('0.1%')
  expect(percent(0.98)).toBe('98%')
  expect(percent(22 / 27)).toBe('81.5%')
})

test('small costs keep their digits', () => {
  expect(usd('0.000126041')).toBe('$0.000126')
  expect(usd('0.0126041')).toBe('$0.0126')
  expect(usd('12.5')).toBe('$12.50')
})

test('times and changes', () => {
  expect(ms(566.7)).toBe('567 ms')
  expect(ms(0.2)).toBe('under 1 ms')
  expect(ms(12_340)).toBe('12.3 s')
  expect(points(-0.51)).toBe('-51 points')
  expect(points(0.03)).toBe('+3 points')
  expect(points(0.01)).toBe('+1 point')
  expect(points(0)).toBe('0 points')
  expect(count(20947)).toBe('20,947')
})
