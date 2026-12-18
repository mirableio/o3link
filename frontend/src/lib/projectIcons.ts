export function defaultIcon(slug: string) {
  return slug === 'all' ? '📥' : slug === 'unsorted' ? '➕' : '📁'
}
export function emoji(value: string) {
  return (
    /[\p{Extended_Pictographic}\p{Regional_Indicator}\u20e3]/u.test(value) &&
    [...new Intl.Segmenter().segment(value)].length === 1
  )
}
export function projectIcon(p: { icon: string; slug: string }) {
  return p.icon || defaultIcon(p.slug)
}
