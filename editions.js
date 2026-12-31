// A corrected recording supersedes an old capture. Different chips, ports,
// arrangements and supplementary discs remain available as alternate packs.
const replacements = new Map([['If_FM_Towns_2025','If_FM_Towns']])

export function currentPacks(albums) {
  const ids = new Map(albums.map(a=>[a.id,a]))
  for (const a of albums) {
    a.replacedBy = ids.get(replacements.get(a.id))
    a.archived = []
  }
  for (const a of albums) if (a.replacedBy) a.replacedBy.archived.push(a)
  const current = albums.filter(a=>!a.replacedBy)
  for (const a of albums) a.siblings = current.filter(b=>b.game===a.game)
  return current
}

function priority(a,chip) {
  const extra = /Sound Effects|Voices|Additional Tracks|Title Variations/.test(a.variant)
  if (extra) return 2
  // Choose the dedicated PSG / PC Speaker pack over mixed FM + PSG when requested.
  return chip && a.groups.chips.length>1 ? 1 : 0
}
function prefer(a,b,chip) {
  return priority(a,chip)-priority(b,chip)
    || b.release.published_at.localeCompare(a.release.published_at)
    || b.version.localeCompare(a.version,'en',{numeric:true})
    || Number(/Arrang/.test(a.variant))-Number(/Arrang/.test(b.variant))
    || b.tracks.length-a.tracks.length
    || a.id.localeCompare(b.id,'en')
}

export function latestPerGame(matches,chip) {
  const selected = new Map()
  for (const a of matches) {
    const previous = selected.get(a.game)
    if (!previous || prefer(a,previous,chip)<0) selected.set(a.game,a)
  }
  return [...selected.values()].sort((a,b)=>
    b.release.published_at.localeCompare(a.release.published_at) ||
    a.game.localeCompare(b.game,'en',{numeric:true,sensitivity:'base'}))
}
