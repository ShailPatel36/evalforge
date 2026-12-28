/** A typed amount of zero or more. Anything else is NaN, which fails every range check. */
export const toNumber = (text: string) => (/^\d*\.?\d+$/.test(text.trim()) ? Number(text) : NaN)
