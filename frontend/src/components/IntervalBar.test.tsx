import { render, screen } from '@testing-library/react'
import { IntervalBar } from './IntervalBar'

test('IntervalBar has a text equivalent', () => {
  render(<IntervalBar low={-0.6} delta={-0.51} high={-0.41} reach={0.6} />)
  expect(screen.getByRole('img', { name: '-51 points, 95% interval -60 to -41' })).toBeInTheDocument()
})

test('it stays inside the drawing when everything is zero', () => {
  const { container } = render(<IntervalBar low={0} delta={0} high={0} reach={0} />)
  expect(Number(container.querySelector('circle')!.getAttribute('cx'))).toBe(100)
})
