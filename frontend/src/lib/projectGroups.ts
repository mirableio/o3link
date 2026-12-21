export function projectGroups<T extends { id: string; category?: string }>(projects: T[]) {
  const fixed = (p: T) => !p.id || p.id === 'unsorted'
  return [
    { name: 'Projects', items: projects.filter(fixed) },
    ...['Work', 'Personal'].map((name) => ({
      name,
      items: projects.filter((p) => !fixed(p) && (p.category || 'Work') === name),
    })),
  ].filter((group) => group.items.length)
}
