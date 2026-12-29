const KEY = 'evalforge-my-name'
/** The name a person last signed something with, kept in this browser only. */
export const myName = () => localStorage.getItem(KEY) ?? ''
export const rememberMyName = (name: string) => localStorage.setItem(KEY, name)
