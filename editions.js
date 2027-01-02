// A corrected recording supersedes an old capture. Different chips, ports,
// arrangements and supplementary discs remain available as alternate packs.
const replacements = new Map([['If_FM_Towns_2025','If_FM_Towns']])

// Keep the original hardware names in the credits and old links, but use
// the same system filters for a compilation and a single-system pack.
const systemAliases = new Map([
  ['Nintendo Family Computer','Nintendo Entertainment System'],
  ['Famicom','Nintendo Entertainment System'], ['NES','Nintendo Entertainment System'],
  ['NEC PC-9801','PC-98'], ['PC-9801','PC-98'],
  ['PC Engine','NEC PC Engine'], ['PCE','NEC PC Engine']
])

export function msxSystem(name) {
  if (!name) return
  const key = name.replace(/[\s_-]/g,'').toUpperCase()
  if (key==='MSX' || key==='MSX1') return 'MSX'
  if (key==='MSX2') return 'MSX2'
  if (key==='MSX2+' || key==='MSX2PLUS') return 'MSX2+'
  if (key==='MSXTR' || key==='MSXTURBOR') return 'MSX turbo R'
}

export const catalogueSystem = name => msxSystem(name) || systemAliases.get(name) || name

export function packSystems(album) {
  return [...new Set([album.platform, ...album.tracks.map(t=>t.sourceSystem)].filter(Boolean).map(catalogueSystem))]
}

// VGM playback still consumes the original device names and order. The
// catalogue has one count-aware label for each physical chip model.
export const chipModel = name => name.replace(/^2[×x]\s*/i,'').replace(/ ×2$/,'')
  .replace(/^DMG$/, 'Game Boy DMG').replace(/^YMF292 \(SCSP\)$/, 'YMF292')
export const chipLabel = name =>
  (/^2[×x]| ×2$/i.test(name) ? '2×' : '') + chipModel(name)

export function chipQuery(query, choices) {
  // Accept pasted clock labels, ASCII keyboards and the SCSP abbreviation.
  const key = s=>s.toLowerCase().replace(/\s+/g,'').replace(/×/g,'x')
    .replace(/(.+)x2$/, '2x$1').replace(/ymf292\(scsp\)|scsp$/, 'ymf292')
  const term=key(query)
  return choices.find(c=>key(c)===term)
}

export function deviceLabels(chips) {
  const models = new Map()
  for (const raw of chips) {
    const model = chipModel(raw)
    const label = chipLabel(raw)
    if (!models.has(model) || label !== model) models.set(model,label)
  }
  return [...models.values()]
}

export function packChips(tracks) {
  const filters = [...new Set(tracks.flatMap(t=>deviceLabels(t.chips)))]
  const summary = deviceLabels(filters)
  const mixed = new Set(filters.filter(label=>!summary.includes(label)))
  return {filters,summary,mixed}
}

export function matchingTracks(album, {systems, chips}, tracks=album.tracks) {
  const system = catalogueSystem(systems)
  const filterSystem = system && (system!==catalogueSystem(album.platform) ||
    (msxSystem(system) && album.tracks.some(t=>t.sourceSystem)))
  const chip = chips && chipLabel(chips)
  if (!filterSystem && !chip) return tracks
  return tracks.filter(t=>(!filterSystem || catalogueSystem(t.sourceSystem || album.platform)===system) &&
    (!chip || deviceLabels(t.chips).includes(chip)))
}

export function ownerRating(album, ratings) {
  const score = ratings[album.id]
  return [3,4,4.5].includes(score) ? score : 3
}

export function currentPacks(albums) {
  const ids = new Map(albums.map(a=>[a.id,a]))
  for (const a of albums) {
    a.replacedBy = ids.get(replacements.get(a.id))
    a.archived = []
  }
  for (const a of albums) if (a.replacedBy) a.replacedBy.archived.push(a)
  const current = albums.filter(a=>!a.replacedBy)
  for (const a of albums) {
    a.family = current.filter(b=>b.game===a.game)
    a.siblings = a.family.filter(b=>b.part===a.part)
  }
  return current
}

// The pack version, release tag and edition are independent. In particular,
// different ZIPs may carry the same version, even within one edition.
export function versionTree(album) {
  const platforms = new Map()
  const selected = album.replacedBy || album
  const order = [...album.family].sort((a,b)=>
    (b.platform===selected.platform)-(a.platform===selected.platform) ||
    a.platform.localeCompare(b.platform,'en') || (a.part||0)-(b.part||0) ||
    priority(a)-priority(b) || a.variant.localeCompare(b.variant,'en'))
  let total=0
  for (const pack of order) {
    if (!platforms.has(pack.platform)) platforms.set(pack.platform,[])
    const revisions=[]
    for (const a of [pack,...pack.archived]) {
      revisions.push({asset:a.release,version:a.version,author:a.creator,role:a.creatorRole,
        status:a===pack?'Current':'Archived',recording:a})
      for (const asset of a.history) {
        const info = a.revisionInfo[asset.id]
        revisions.push({asset,version:info.version,author:info.creator,role:info.creatorRole,
          recordingCredit:info.recording,
          status:'Previous'})
      }
    }
    revisions.sort((a,b)=>(b.recording===pack)-(a.recording===pack) ||
      b.asset.published_at.localeCompare(a.asset.published_at))
    platforms.get(pack.platform).push({pack,revisions})
    total+=revisions.length
  }
  return {platforms,total}
}

function priority(a,chip) {
  const extra = /Sound Effects|Voices|Additional Tracks|Title Variations/.test(a.variant)
  if (extra) return 2
  // Choose the dedicated PSG / PC Speaker pack over mixed FM + PSG when requested.
  return chip && new Set(a.groups.chips.map(chipModel)).size>1 ? 1 : 0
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
    const key = a.part ? [a.game, a.part].join('\0') : a.game
    const previous = selected.get(key)
    if (!previous || prefer(a,previous,chip)<0) selected.set(key,a)
  }
  return [...selected.values()].sort((a,b)=>
    b.release.published_at.localeCompare(a.release.published_at) ||
    a.game.localeCompare(b.game,'en',{numeric:true,sensitivity:'base'}))
}

export function listedPacks(matches, params, ratings) {
  // Pick the current edition before ranking so a high score never revives an old capture.
  const packs = params.games && params.versions==='all' ? [...matches] : latestPerGame(matches,params.chips)
  // Both inputs are newest-first. Stable sorting preserves that order on tied scores.
  if (params.sort!=='latest') packs.sort((a,b)=>ownerRating(b,ratings)-ownerRating(a,ratings))
  return packs
}
