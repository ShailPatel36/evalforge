export type Shape = 'list' | 'object'
const WANTED = { list: 'a list, such as [ ]', object: 'an object, such as { }' }

/** Typed JSON of the wanted shape. Empty text has no value, and that is not an error. */
export function parseJson(text: string, shape: Shape): { value?: unknown; error?: string } {
  if (!text.trim()) return {}
  let value: unknown
  let tooLong = false
  try {
    value = JSON.parse(text, (_, x: unknown) => {
      if (Number.isInteger(x) && !Number.isSafeInteger(x)) tooLong = true
      return x
    })
  } catch (error) {
    return { error: `This is not valid JSON: ${(error as Error).message}` }
  }
  if (tooLong) return { error: 'This holds a whole number too long for a browser to keep exactly. Write it in quotes, or use the command line.' }
  const fits = shape === 'list' ? Array.isArray(value) : typeof value === 'object' && value !== null && !Array.isArray(value)
  return fits ? { value } : { error: `This must be ${WANTED[shape]}.` }
}

export const splitList = (text: string) => text.split(',').map((x) => x.trim()).filter(Boolean)
