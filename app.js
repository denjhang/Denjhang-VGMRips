import {readTrack, readRangeTrack, readVgm} from './zip.js?v=md-local-1'
import {aliases} from './aliases.js?v=scope-077032a555b2'
import {createChipPanel} from './chip-panel.js?v=scope-077032a555b2'
import {chipOrder} from './chip-view.js?v=keys-1'
import {createQueue} from './queue.js?v=ps1-1'
import {currentPacks, latestPerGame, listedPacks, ownerRating, versionTree, catalogueSystem, msxSystem, packSystems, matchingTracks,
  chipLabel,chipModel,chipQuery,deviceLabels,packChips} from './editions.js?v=systems-a390e96fa083'

const $ = id => document.getElementById(id)
const root = $('content')
const repo = 'https://github.com/denjhang/Denjhang-VGMRips'
const pageSize = 20
const mdpcTitle = 'MSX研鑚推進委員会 (MDPC)'
// The site uses the Japanese name. Le Mag de MO5.COM renders it in English this way.
const mdpcEnglish = 'MSX Development Promotion Committee'
const mdpcSearch = [mdpcTitle,mdpcEnglish,'MSX研鑽推進委員会','MSX研钻推进委员会','MSX研习推进委员会','MSX研習推進委員會'].join(' ')
const sections = {games:'Games', systems:'Systems', chips:'Sound chips', composers:'Composers',
  companies:'Companies', authors:'Pack authors'}
const sort = (a,b) => a.localeCompare(b, 'en', {numeric:true, sensitivity:'base'})
const unique = list => [...new Set(list.filter(Boolean))]
const normalize = s => s.normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim()
const fmt = n => n.toLocaleString('en')
const size = n => n >= 1048576 ? (n/1048576).toFixed(2)+' MB' : (n/1024).toFixed(2)+' KB'
const sortChips = (a,b)=>{
  const base = c=>chipModel(c).replace(/^YMF292$/,'YMF292 (SCSP)')
  return chipOrder(base(a),base(b)) || sort(base(a),base(b)) || a.length-b.length
}
const nesSystem = catalogueSystem('NES')
const nesApu = 'NES APU'
const isNesSystem = name=>/^(?:nes|nintendo entertainment system(?:\s*\(nes\))?)$/i.test((name||'').trim())
const isNesApu = name=>/^(?:nes|(?:rp)?2a03|nes\s*apu(?:\s*\(2a03\))?)$/i.test((name||'').trim())
const nesLabel = (key,value)=>key==='chips' && value===nesApu ? 'NES APU (2A03)' :
  key==='systems' && value===nesSystem ? nesSystem+' (NES)' : value
const filterLabel = c=>chipModel(c)==='YMF292' ? c+' (SCSP)' : nesLabel('chips',c)
const credits = s => (s || '').split(/,\s*/).map(s=>s.trim()).filter(Boolean)
const companies = s => (s || '').replaceAll('\u00a0',' ').split(/,\s*(?!LLC\b|Inc\b|Ltd\b|Co\b)/i).filter(Boolean)
const trackKey = (a,t) => a.id + '/' + (t.libraryKey ?? t.sha256)
const packUrl = a => '#/pack/' + encodeURIComponent(a.id)
const narutoUrl = a => '#/naruto/' + encodeURIComponent(a.id)
const systemName = a => a.platform + (a.variant === 'Music' ? '' : ' • ' + a.variant)
// Localize only GD3 labels. IDs, filter values, queue entries and audio remain canonical.
const labelMenu = $('music-labels')
let localLabels = getData('music.labels','en') === 'local'
const labelBindings = new WeakMap()
function musicLabel(node,property,read) {
  if (!labelBindings.has(node)) {
    labelBindings.set(node,new Map())
    node.dataset.musicLabel=''
  }
  const records=labelBindings.get(node)
  if (property==='text') {
    if (!records.has(property)) {
      const text=document.createTextNode('')
      node.prepend(text)
      records.set(property,{text})
    }
    const {text}=records.get(property)
    records.get(property).apply=()=>{text.data=read()}
  } else {
    records.set(property,{apply:()=>node.setAttribute(property,read())})
  }
  records.get(property).apply()
  return node
}
function musicButton(node,read) {
  musicLabel(node,'title',read)
  return musicLabel(node,'aria-label',read)
}
for (const choice of labelMenu.querySelectorAll('input'))
  choice.checked = choice.value === (localLabels ? 'local' : 'en')
labelMenu.onchange = event=>{
  localLabels=event.target.value==='local'
  save('music.labels',event.target.value)
  for (const node of document.querySelectorAll('[data-music-label]'))
    for (const binding of labelBindings.get(node)?.values() || []) binding.apply()
  const heading=root.querySelector('h1')
  if (heading) document.title=heading.textContent+" • Denjhang's VGMRIPS"
}
function labelRow(title,style) {
  const row=el('div',null,'label-row '+style)
  row.append(el('span',title),labelMenu)
  return row
}
const localField = (obj,key) => String(obj?.[key+'Ja'] || '').trim()
function gd3(obj,key) {
  return (localLabels && localField(obj,key)) || obj?.[key] || ''
}
function trackField(a,t,key) {
  if (key==='system' && msxSystem(t.sourceSystem)) return catalogueSystem(t.sourceSystem)
  if (localLabels && localField(t,key)) return localField(t,key)
  if (t[key] && t[key]!==a[key]) return t[key]
  return gd3(a,key)
}
function packLabel(a) {
  const game=gd3(a,'game')
  if (a.part) return gd3(a,'title')
  return game + (a.variant!=='Music' && !a.game.endsWith(' '+a.variant) ? ' ('+a.variant+')' :
    a.siblings.length>1 ? ' ('+a.platform+')' : '')
}
const gameLabels=new Map(), composerLabels=new Map(), albumLabels=new WeakMap()
function rememberLabel(map,key,local) {
  if (!key || !local || key===local) return
  if (map.has(key) && map.get(key)!==local) map.set(key,null)
  else map.set(key,local)
}
function indexLabels(a) {
  const map=new Map()
  albumLabels.set(a,map)
  rememberLabel(gameLabels,a.game,localField(a,'game'))
  for (const item of [a,...a.tracks]) {
    if (!item.credit || !localField(item,'credit') || item.creditRole) continue
    const english=credits(item.credit), names=localField(item,'credit').split(/\s*[,，、]\s*/).filter(Boolean)
    if (english.length!==names.length) continue
    for(let i=0;i<english.length;i++) {
      rememberLabel(map,english[i],names[i])
      rememberLabel(composerLabels,english[i],names[i])
    }
  }
}
function groupLabel(key,name,a) {
  if (!localLabels) return name
  if (key==='games') return gameLabels.get(name) || name
  if (key==='composers') return (a ? albumLabels.get(a)?.get(name) : composerLabels.get(name)) || name
  return name
}
const canPlay = (a,t) => db.player && (t.rendered || db.embeddedRoms || !t.chips.includes('YMF278B'))
const downloadCount = n => fmt(n)+' download'+(n===1?'':'s')
const hash = params => '#/latest?' + new URLSearchParams(Object.entries(params).filter(([,v])=>v))
const group = (key, value) => hash({[key]:value})
const countLabel = a => a.tracks.length + (/Sound Effects|Voices/.test(a.variant) ? ' track' : ' song') + (a.tracks.length === 1 ? '' : 's')
function duration(samples) {
  const secs = Math.round(samples/44100)
  return Math.floor(secs/60) + ':' + String(secs%60).padStart(2,'0')
}
function el(tag, text, style) {
  const node = document.createElement(tag)
  if (typeof text==='function') musicLabel(node,'text',text)
  else if (text != null) node.textContent = text
  if (style) node.className = style
  return node
}
function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg')
  const use = document.createElementNS(svg.namespaceURI,'use')
  use.setAttribute('href','#' + name)
  svg.append(use)
  svg.setAttribute('aria-hidden','true')
  return svg
}
function link(label, url, style) {
  const anchor = el('a',label,style)
  anchor.href = url
  if (url.startsWith('https:')) { anchor.target='_blank'; anchor.rel='noopener' }
  return anchor
}
function action(label, fn, symbol, style) {
  const b = el('button',symbol ? '' : label,style)
  b.type = 'button'
  if (symbol) {
    if (typeof label==='function') musicButton(b,label)
    else { b.title = label; b.setAttribute('aria-label',label) }
    b.append(icon(symbol))
  }
  b.onclick = fn
  return b
}
function getData(name, defaultValue) {
  try { return JSON.parse(localStorage.getItem('vgm.'+name)) ?? defaultValue } catch { return defaultValue }
}
function save(name, value) {
  try { localStorage.setItem('vgm.'+name,JSON.stringify(value)) } catch { /* memory-only in private browsing */ }
}
let db, available, current, file, playing, generation = 0
let presets = {}
let nextCursor, muted = false
const playLength = t => t.samples + t.loop
const validScore = n => Number.isInteger(n) && n>=1 && n<=5
function readRatings() {
  const map = getData('ratings',{})
  return Object.fromEntries(Object.entries(map).filter(([id,n])=>validScore(n) && db.albums.some(a=>a.id===id)))
}
let ratings = {}, lastVote = new Map()
window.addEventListener('storage',e=>{
  if (!db || (e.key!==null && e.key!=='vgm.ratings')) return
  ratings = readRatings()
  for(const row of root.querySelectorAll('.rating')) row.refresh?.()
})
const saved = new Set(getData('playlist',[]))
const library = new Map()
const publishedTrack = new WeakMap()
function repairChoice(t) {
  if (!t.repair) return t
  // Keep the published song's playlist identity while using the preview's timing and bytes.
  const preview = {...t,...t.repair,libraryKey:t.libraryKey ?? t.sha256,
    mediaSite:false,mdAudio:false,pageEncoding:null}
  publishedTrack.set(preview,t)
  return preview
}
// Keep catalogue and search labels consistent. Upload times and ZIP identities stay intact.
const siteRegion = /^(?:Taiwan|Taiwanese|台灣|臺灣|台湾|臺湾|Japan|日本|USA|U\.S\.A\.?|United States|美國|美国|北美|North America|Europe|歐洲|欧洲|China|中國|中国|Hong Kong|香港|Korea|South Korea|韓國|韩国|World|全球|JP|JPN|TW|TWN|CN|US|EU)$/i
function siteReleaseName(value) {
  if (!value) return value
  let text = value
  while (true) {
    const m = /\s*[（(【\[]([^()（）【】\[\]]+)[）)】\]]\s*$/.exec(text)
    if (!m || !text.slice(0,m.index).trim() ||
        !m[1].split(/[,，、/／]/).every(s=>siteRegion.test(s.trim()))) return text
    text = text.slice(0,m.index).trimEnd()
  }
}
function siteReleaseText(text) {
  return text.replace(/\bTaiwan(?:ese)?(?=\s+DOS\s+(?:release|editions?)\b)/gi,'Traditional Chinese')
    .replace(/(?:台|臺)[灣湾](?:語|语)?(?=(?:版|遊戲|游戏|作品|本地化))/g,
      (label,i,s)=>/[湾语]/.test(label) || s.startsWith('游戏',i+label.length) ? '繁体中文':'繁體中文')
}
function prepareReleaseDisplay(a) {
  const year = String(a.releaseDate ?? '').match(/(?:^|\D)((?:18|19|20|21)\d{2})(?!\d)/)
  if (year) a.releaseDate=year[1]
  for (const key of ['title','game','gameJa','gameZh','variant']) {
    if (typeof a[key]==='string') a[key]=siteReleaseName(a[key])
  }
  for (const key of ['notes','attribution']) {
    if (typeof a[key]==='string') a[key]=siteReleaseText(a[key])
  }
  for (const source of a.sources || []) {
    if (Array.isArray(source) && typeof source[0]==='string') source[0]=siteReleaseText(source[0])
  }
}
function prepare(a) {
  prepareReleaseDisplay(a)
  indexLabels(a)
  const people = unique(a.tracks.flatMap(t=>t.creditRole ? [] : credits(t.credit)))
  a.musicians = credits(a.credit)
  if (!a.musicians.length) a.musicians = people
  const chips = packChips(a.tracks)
  a.devices = chips.summary.sort(sortChips)
  a.mixedChips = chips.mixed
  // Mark an edition's extra chip only on tracks that actually use it.
  if (chips.filters.includes(a.variant) && a.tracks.some(t=>!deviceLabels(t.chips).includes(a.variant)))
    a.mixedChips.add(chipModel(a.variant))
  a.groups = {
    games:[a.game], systems:packSystems(a), chips:chips.filters,
    composers:unique([...a.musicians,...people]),
    companies:unique([...companies(a.developer),...companies(a.publisher)]),
    authors:credits(a.creator).map(x=>/^denjhang$/i.test(x)?'denjhang':x)
  }
  const otherNames = Object.entries(aliases).filter(([k])=>a.game.includes(k)||a.platform===k).map(([,v])=>v)
  a.search = normalize([a.title,a.titleJa,a.game,a.gameJa,a.system,a.systemJa,a.creditJa,a.platform,a.variant,a.hardware,a.credit,a.creator,
    a.developer,a.publisher,a.id,a.release.tag,a.releaseDate,a.version,a.attribution,a.collection,a.archiveKey,a.series,isMDPC(a) ? mdpcSearch : '',
    ...a.history.map(r=>r.tag),...a.groups.chips,...otherNames].join(' '))
  for (const [i,t] of a.tracks.entries()) {
    t.search = normalize([t.title,t.titleJa,t.credit,t.creditJa,t.game,t.gameJa,t.system,t.systemJa,t.section,t.sourceSystem,catalogueSystem(t.sourceSystem),t.issue,...t.chips].join(' '))
    // N64 and PlayStation playlists retain source numbers across gaps and split packs.
    const sourceNumber = ['Nintendo 64','Sony PlayStation','Sony PlayStation 2'].includes(a.platform) && /^(\d+) /.exec(t.member)
    t.number = sourceNumber ? sourceNumber[1] : String(i+1).padStart(a.tracks.length>=100?3:2,'0')
    const chosen=repairChoice(t)
    a.tracks[i]=chosen
    library.set(trackKey(a,chosen),[a,chosen])
  }
}

function bodyImage(a, url = a.images[0]) {
  if (!url) return el('div','No screenshot','empty-art')
  const img = el('img')
  img.src = url
  musicLabel(img,'alt',()=>a.imageCredits?.[a.images.indexOf(url)] || a.screenCredit?.caption || gd3(a,'game') + (url.endsWith('.png')?' screenshot':' cover'))
  img.loading = 'lazy'
  return img
}
function addTags(parent, key, values, limit = 999, album) {
  for (const v of values.slice(0,limit)) parent.append(link(key==='composers'?()=>groupLabel(key,v,album):nesLabel(key,v),
    group(key,v),'tag'))
  if (values.length>limit) {
    const more = action('+' + (values.length-limit),()=>{more.remove();addTags(parent,key,values.slice(limit),999,album)},null,'tag')
    more.title = 'Show all names'
    parent.append(more)
  }
}
function metadata(a, full = false, tracks=a.tracks) {
  const dl = el('dl',null,'metadata')
  function row(label,key,items) {
    const data = el('dd')
    data.dataset.label = label + ':'
    if (key) addTags(data,key,items,full ? items.length : 5,a)
    else data.textContent = items
    dl.append(el('dt',label + ':'),data)
  }
  row(full ? 'Sound chips':'Chips','chips',tracks===a.tracks ? a.devices : packChips(tracks).summary.sort(sortChips))
  if (full) row('Systems','systems',a.groups.systems)
  const role=a.creditRole || (/Voices/.test(a.variant)?'Voice cast':/Sound Effects/.test(a.variant)?'Sound':'Music')
  if (full) row(role,'composers',a.musicians)
  if (a.developer) row(a.developerRole || 'Developer','companies',companies(a.developer))
  if (a.publisher) row(a.publisherRole || 'Publisher','companies',companies(a.publisher))
  if (!full) {
    row('Systems','systems',a.groups.systems)
    row(role,'composers',a.musicians)
  }
  row(a.creatorRole || 'Pack author','authors',a.groups.authors)
  if (full && a.releaseDate) row(a.dateRole || 'Release year',null,a.releaseDate)
  return dl
}
function rating(a) {
  const box = el('div',null,'rating')
  const line = el('div')
  const label = el('small')
  const preset = ownerRating(a,presets)
  let ephemeral = false
  function draw(hover) {
    const mine = ratings[a.id]
    const value = hover || mine || preset
    Array.from(line.children).forEach((star,i)=>{
      star.classList.toggle('filled',i+1<=value)
      star.classList.toggle('half',i+0.5===value)
      star.textContent = i+1<=value ? '★':'☆'
      star.setAttribute('aria-pressed',String(i+1===mine))
    })
    label.textContent = (hover ? 'Rate ' : mine ? (ephemeral ? 'Session rating ' : 'Your rating ') : "Denjhang's rating ")+value+'/5'
    label.title = mine ? 'Select the same star again to reset your rating.' : 'Default score. Choose a star to save your own rating in this browser.'
  }
  for (let n=1;n<=5;n++) {
    const star = action('★',()=>{
      const now = performance.now()
      if (now-(lastVote.get(a.id) ?? -Infinity)<1200) return
      lastVote.set(a.id,now)
      if (!ephemeral) ratings=readRatings()
      if (ratings[a.id]===n) delete ratings[a.id]
      else ratings[a.id]=n
      try {
        localStorage.setItem('vgm.ratings',JSON.stringify(ratings))
        ephemeral=false
      } catch { ephemeral=true }
      draw()
    })
    star.title = 'Rate '+n+'/5 on this device'
    star.setAttribute('aria-label',star.title)
    star.onmouseenter = ()=>draw(n)
    line.append(star)
  }
  box.refresh = line.onmouseleave = ()=>draw()
  draw()
  box.append(line,label)
  return box
}
const releaseLabel = asset => asset.tag==='naruto archive' ? 'naruto collection' : asset.tag
const siteReleaseTag = asset => /(?:^|[-_])(?:19|20)\d{2}(?:[-_]\d{2}){1,2}$/.test(asset.tag) ? 'Release' : releaseLabel(asset)
const releasePage = asset => asset.sourcePage || (asset.tag==='naruto archive' ? '#/naruto' : repo+'/releases/tag/'+asset.tag)

const mapper666 = {
  expanded:'Castlevania_-_Symphony_of_the_Night_NES_RC666',
  standard:'Castlevania_-_Symphony_of_the_Night_NES_2A03'
}
function editionLabel(a,expanded,standard='Original') {
  if (a.id===mapper666.expanded) return 'Mapper 666 · RC666'
  if (a.id===mapper666.standard) return 'Standard · 2A03'
  return expanded ? 'Enhanced · '+a.variant : standard
}

function enhancedEditions() {
  return db.albums.filter(a=>a.id===mapper666.expanded || a.enhancedFrom || a.release.tag.startsWith('md-ymz-'))
}

function originalFor(a) {
  const id=a.id===mapper666.expanded ? mapper666.standard : a.enhancedFrom || a.id.replace(/_YMZ280B$/,'')
  return db.albums.find(b=>b.id===id && b!==a)
}

function enhancedPage() {
  const page=el('article',null,'updates enhanced-editions')
  page.append(link('‹  Updates','#/updates','artist-back'),el('h1','Enhanced Editions'))
  page.append(el('h2','Why we make these editions','edition-why'))
  page.append(el('p','We make these editions so you can hear individual parts more clearly and compare different versions of the same music.'))
  page.append(el('p','On the Mega Drive, Paprium and Earthion mix several PCM voices into the single 8-bit DAC on the YM2612. We take the voices before that step and play the original samples separately on a YMZ280B, keeping the FM and PSG parts intact.'))
  for (const a of enhancedEditions()) {
    const original=originalFor(a)
    const row=el('section',null,'edition-pair')
    if (a.images?.length) {
      const art=el('img')
      art.src=a.images[0]
      art.alt=''
      row.append(art)
    }
    const details=el('div')
    details.append(el('small',a.platform+' · '+countLabel(a)), el('h2',()=>gd3(a,'game')))
    details.append(el('p',()=>gd3(a,'credit')))
    const separate=a.tracks.filter(t=>t.chips.includes('YMZ280B')).length
    if (a.id==='Paprium_YMZ280B')
      details.append(el('p','All 52 tracks use separate PCM voices. In 15 tracks, up to five voices briefly overlap.'))
    else if (a.id==='Earthion_YMZ280B' && separate===29)
      details.append(el('p',separate+' tracks use separate PCM voices. The other '+(a.tracks.length-separate)+' have no PCM and keep the original recording.'))
    else if (a.id===mapper666.expanded)
      details.append(el('p','The NES game includes two arrangements of the same music. Press Select on the title screen to switch between the Mapper 666 expansion (RC666) and the standard 2A03 soundtrack.'))
    const actions=el('div',null,'edition-links')
    actions.append(link(editionLabel(a,true),packUrl(a),'btn'))
    if (original) actions.append(link(editionLabel(original,false),packUrl(original),'btn subtle'))
    details.append(actions)
    row.append(details)
    page.append(row)
  }
  root.append(page)
}

function editionNav(a) {
  const matches=enhancedEditions().filter(b=>b===a || originalFor(b)===a)
  if (!matches.length) return
  const nav=el('nav',null,'artist-nav edition-nav')
  nav.setAttribute('aria-label','Recording versions')
  nav.append(link('‹  Enhanced Editions','#/enhanced','artist-back'))
  for (const match of matches) {
    const alt=match===a ? originalFor(a) : match
    if (alt) nav.append(link(editionLabel(alt,alt===match,'Original version'),packUrl(alt)))
  }
  root.append(nav)
}

function updates() {
  const page=el('article',null,'updates')
  page.append(el('h1','Updates'))
  const collections=db.albums.filter(a=>a.collection==='naruto')
  const repairs=db.albums.filter(a=>a.tracks.some(t=>publishedTrack.has(t)))
  const count=albums=>albums.reduce((sum,a)=>sum+a.tracks.length,0)
  const revised=repairs.reduce((sum,a)=>sum+a.tracks.filter(t=>publishedTrack.has(t)).length,0)
  const dos=db.albums.filter(a=>a.release.tag==='dos-v1.00')
  function entry(title,url,description,packs,tracks) {
    const row=link('',url,'update-entry')
    const item=el('div')
    item.append(el('h2',title),el('p',description))
    row.append(item,el('small',packs+(packs===1?' pack':' packs')+' · '+tracks+(tracks===1?' track':' tracks')))
    page.append(row)
  }
  const enhanced=enhancedEditions()
  if (enhanced.length)
    entry('Enhanced Editions','#/enhanced',
      'Compare the Mapper 666 and 2A03 arrangements of Castlevania on NES, or hear separate PCM voices on YMZ280B in Paprium and Earthion.',enhanced.length,count(enhanced))
  if (collections.length) {
    const news='KARASYS2, Shining Crystal on PSG, 8Bit Music Power Final and two MSXplay arrangements.'
    entry('naruto archive','#/naruto',news,collections.length,count(collections))
  }
  const mdpc=db.albums.filter(isMDPC)
  if (mdpc.length)
    entry(mdpcTitle,'#/mdpc','DM-SYSTEM2, aro’s MSXplay voice arrangements and μ samples for MSX turbo R.',mdpc.length,count(mdpc))
  const musicSets=[
    ['MSX music disks','MSX music disks','Out Run, SMS BIOS and Realfun 3.'],
    ['mmlbox','mmlbox','MSX arrangements by source package and sound hardware.'],
    ['WING and MUCOM88','MUCOM88','PC-8801 transcriptions and the separate Bare Knuckle samples.']
  ]
  for (const [title,key,description] of musicSets) {
    const group=db.albums.filter(a=>a.series?.includes(key))
    if (group.length) entry(title,group.length===1?'#/pack/'+group[0].id:hash({q:key,sort:'latest',series:key}),description,group.length,count(group))
  }
  if (dos.length) {
    entry('DOS · OPL2',hash({systems:'DOS',sort:'latest',q:'dos-v1.00'}),
      'Xuan-Yuan Sword I, II, The Dance of the Maple Leaves and Flame Dragon 2.',dos.length,count(dos))
  }
  if (revised) entry('Mega Drive repair previews','#/repairs',
    'Compare the revised tracks with the original recordings.',repairs.length,revised)
  page.append(link('Browse recent releases','#/latest?sort=latest','matches'))
  root.append(page)
}

// Run within the click, before the user gesture expires. Text links still
// open a pack silently and can be bookmarked or opened in a new tab.
function packPlay(a,url) {
  if (!a.tracks.some(t=>canPlay(a,t)) || db.audio==='none') return null
  return action(()=>'Play '+packLabel(a),()=>{
    history.pushState(null,'',url)
    route()
    if (current===a && transport) transport.play(transport.entries[0][1])
  },'play','pack-play')
}

function isAtelierMSX(a) {
  return a.collection==='naruto' && (a.archiveKey==='BB' || a.archiveKey==='CS')
}
function archiveEntry(a,url,readTitle,detail) {
  const item=el('div',null,'archive-entry')
  const play=packPlay(a,url)
  const info=link('',url,'archive-info')
  musicLabel(info,'title',()=>'Open archive album · '+packLabel(a))
  const title=el('span',readTitle)
  title.append(el('small',()=>[detail,localLabels ? '' : a.gameJa,a.devices.join(' + ')].filter(Boolean).join('   ·   ')))
  const total=a.tracks.reduce((sum,t)=>sum+t.samples,0)
  info.append(title,el('span',a.tracks.length+(a.tracks.length===1?' track':' tracks')),el('time',duration(total)))
  item.append(play || el('span'),info)
  return item
}

function isMDPC(a) {
  return a.release.sourcePage?.startsWith('https://mdpc.dousetsu.com/')
}

function mdpcArchive() {
  const albums=db.albums.filter(isMDPC)
  const count=albums.reduce((sum,a)=>sum+a.tracks.length,0)
  const head=el('div',null,'artist-head')
  head.append(link('‹  Updates','#/updates','artist-back'),el('h1',mdpcTitle),
    el('p',mdpcEnglish+'   ·   '+albums.length+' albums   ·   '+count+' tracks'))
  root.append(head)
  const sections=new Map([
    ['DM-SYSTEM2','DM-SYSTEM2 · music.zip'],
    ['aro MSXplay','aro · MSXplay'],
    ['μ samples','μ · MSX turbo R']
  ])
  for (const a of albums) {
    if (!sections.has(a.series)) sections.set(a.series,a.series || 'Other albums')
  }
  for (const [series,label] of sections) {
    const records=albums.filter(a=>a.series===series)
    if (!records.length) continue
    const first=records[0]
    const section=el('section',null,'artist-set')
    const aside=el('div',null,'archive-origin')
    const cover=link('',packUrl(first))
    cover.append(bodyImage(first))
    aside.append(cover)
    const list=el('div')
    list.append(el('h2',label))
    for (const a of records) list.append(archiveEntry(a,packUrl(a),()=>gd3(a,'game'),a.platform))
    section.append(aside,list)
    root.append(section)
  }
}

function narutoArchive() {
  const atelier=['root','BB','CS']
  const albums = db.albums.filter(a=>a.collection==='naruto').sort((a,b)=>a.archiveOrder-b.archiveOrder)
  const count = albums.reduce((sum,a)=>sum+a.tracks.length,0)
  const head=el('div',null,'artist-head')
  const bio=el('p','成瀬和彦  /  なると  /  naruto2413   ·   '+albums.length+' albums   ·   '+count+' tracks')
  head.append(el('h1','naruto • Kazuhiko Naruse'),bio)
  root.append(head)
  for (const [key,label] of [['root','Private Atelier “Ｎ”'],['kss','Hello! KSS♪'],['bandcamp','Bandcamp albums'],['fmhall','MSX-FAN · FM Music Hall'],['nv','NV Magazine'],['games','Games and cartridge albums'],['drv','Drivers and arrangements'],['disk','MSX music disks']]) {
    const section=el('section',null,'artist-set')
    const records=albums.filter(a=>{
      const group=a.archiveGroup || (atelier.includes(a.archiveKey) ? 'root' : 'kss')
      return key===group
    })
    if (!records.length) continue
    const aside=el('div',null,'archive-origin')
    const picture=key==='root' ? records[0] : records.find(a=>a.archiveKey==='SF_BGM') || records[0]
    const anchor=link('',narutoUrl(picture))
    // Preserve both site screenshots. Use the first release cover for Bandcamp.
    const siteImage=picture.images.find(url=>url.endsWith('.png')) || picture.images[0]
    const image=bodyImage(picture,siteImage)
    const caption=archiveCredit(picture,picture.images.indexOf(siteImage))
    if (caption) anchor.title=caption
    anchor.append(image)
    aside.append(anchor)
    const list=el('div')
    list.append(el('h2',label),el('p',key==='games' ?
      'Shining Crystal includes separate MSX-MUSIC and PSG albums. Track 11 on 8Bit Music Power Final is AI Bomb 8MP Edit by naruto.' :
      key==='drv' ?
      'MoonDriver, NRTDRV, two MGS arrangements and all 26 songs from KARASYS2.' :
      key==='fmhall' ?
      'Three issues, 23 submissions in program order. Each issue includes one piece by naruto alongside the other contributors.' :
      key==='disk' ?
      'Interpreter Music Library#1 collects five soundtrack sections and five SWEETEY2 arrangements. A separate BASIC program adds one more track.' :
      key==='nv' ?
      'Music from the original magazine disks, grouped by issue. Disk A features Battle Stations and the Soul Break opening.' :
      key==='bandcamp' ?
      'Three albums by naruto2413 in release order. My Early 90s MSX-MUSIC Tracks keeps the original 30 pieces first, followed by 19 OPX tracks and an MSX-FAN arrangement.' :
      key==='root' ?
      'The original 24 tracks cover Famicom, PC Engine, MSX and PC-98. The two VRC6 studies use SCC for the expansion parts. Rockman has a separate album of 16 SCC arrangements.' +
      (records.some(isAtelierMSX) ? ' Battle Stations and Cream Soda each have a separate MSX album.' : '') :
      'The 11 original KSS releases in website order, including all 37 MSX-FAN tracks and all 32 tracks from Yoshida Kensetsu.','muted'))
    for (const a of records) {
      list.append(archiveEntry(a,narutoUrl(a),()=>gd3(a,'game').replace('Hello! KSS♪ - ','')+(a.archiveKey==='scfm'?' (MSX-MUSIC)':''),
        key==='bandcamp' ? a.releaseDate : ''))
    }
    section.append(aside,list)
    root.append(section)
  }
  root.append(link('More music by naruto',group('composers','naruto'),'matches'))
}

function summary(a,url=packUrl(a),tracks=a.tracks) {
  const row = el('article',null,'pack-row')
  const side = el('div',null,'pack-art')
  const cover = link('',url,'thumbnail')
  cover.append(bodyImage(a))
  if(a.screenCredit) {
    cover.append(el('span',a.screenCredit.label,'screen-label'))
    cover.title=a.screenCredit.caption
  }
  side.append(cover,rating(a))
  const main = el('div',null,'pack-info')
  const title = el('h2',null,'pack-title')
  const name = link(()=>packLabel(a),url)
  const play=packPlay(a,url)
  const download = link(countLabel(a)+' • '+size(a.release.size),a.release.url,'mini-download')
  download.append(icon('download'))
  download.title = 'Download pack '+a.version+' • '+siteReleaseTag(a.release)+' • '+a.release.name
  if (play) {
    const label=el('span')
    label.append(play,name)
    title.append(label,download)
  } else title.append(name,download)
  const stats = el('small',null,'stats')
  const downloads = a.release.download_count
  if (downloads != null) stats.append(downloadCount(downloads)+' • ')
  stats.append('Pack ' + a.version + ' • ',
    link(siteReleaseTag(a.release),releasePage(a.release)))
  if (a.siblings.length>1) stats.append(' • ',link(a.siblings.length+' versions',hash({games:a.game,versions:'all'})))
  if (a.family.length>1 || a.history.length || a.archived.length)
    stats.append(' • ',link('Version tree',packUrl(a)+'?tree=1'))
  main.append(title,metadata(a,false,tracks),stats)
  row.append(side,main)
  return row
}

function alphabet(active, to) {
  const letters = el('nav',null,'buttons alphabet')
  letters.setAttribute('aria-label','Filter by title')
  for (const initial of ['All','#',...'ABCDEFGHIJKLMNOPQRSTUVWXYZ']) {
    const a = link(initial,to(initial==='All'?'':initial))
    if (initial===(active||'All')) a.setAttribute('aria-current','true')
    letters.append(a)
  }
  return letters
}
function starts(name, letter) {
  return !letter || (letter==='#' ? !/^[a-z]/i.test(name) : name.toUpperCase().startsWith(letter))
}
function pagination(page,pages,params) {
  const bar = el('div',null,'pagination')
  const buttons = el('nav',null,'buttons')
  buttons.setAttribute('aria-label','Page')
  function add(label,n) {
    const node = n<=0 || n>pages ? el('span',label) : link(label,hash({...params,page:n}))
    if (label===page) node.setAttribute('aria-current','page')
    buttons.append(node)
  }
  add('«',page-1)
  for (let i=1;i<=pages;i++) add(i,i)
  add('»',page+1)
  const select = el('select')
  select.setAttribute('aria-label','Go to page')
  select.add(new Option('Go to page…',''))
  for (let i=1;i<=pages;i++) select.add(new Option('Page '+i,String(i)))
  select.onchange = ()=>{if(select.value) location.hash=hash({...params,page:select.value})}
  bar.append(buttons,select)
  return bar
}
function findTracks(a,q) {
  const terms = normalize(q).split(/\s+/).filter(w=>w && !a.search.includes(w))
  return terms.length ? a.tracks.filter(t=>terms.every(w=>t.search.includes(w))) : a.tracks
}
function directory(key,p) {
  const heading = {chips:'Browse by sound chip',composers:'Browse by composer',games:'Browse by game',
    systems:'Browse by system',companies:'Browse by company',authors:'Browse by pack author'}[key]
  root.append(el('h1',heading))
  const counts = new Map()
  for (const a of available) for (const v of a.groups[key]) counts.set(v,(counts.get(v)||0)+1)
  const entries = [...counts]
  if (entries.length>30) root.append(alphabet(p.letter,letter=>'#/'+key+'?'+new URLSearchParams({letter})))
  const grid = el('div',null,'directory')
  entries.sort(([a,x],[b,y])=>key==='chips'?sortChips(a,b):['systems','authors'].includes(key)? y-x || sort(a,b) : sort(a,b))
  for (const [value,count] of entries) {
    if (!starts(value,p.letter)) continue
    const item = link(()=>key==='chips'?filterLabel(value):nesLabel(key,groupLabel(key,value)),group(key,value))
    item.append(el('b',count))
    grid.append(item)
  }
  root.append(grid.childElementCount?grid:el('p','No entries found.','message'))
}
function filtersFor(params={}) {
  const filters = el('div',null,'refine')
  for (const key of ['systems','chips']) {
    const choose = el('select')
    choose.setAttribute('aria-label',sections[key])
    choose.add(new Option('All '+sections[key].toLowerCase(),''))
    for (const v of unique(available.flatMap(a=>a.groups[key])).sort(key==='chips'?sortChips:sort)) {
      const option = new Option(nesLabel(key,v),v)
      if (key==='chips') option.title=filterLabel(v)
      choose.add(option)
    }
    choose.value = params[key] || ''
    choose.onchange = ()=>{location.hash=hash({...params,page:null,[key]:choose.value})}
    const label = el('label',key==='systems'?'System':'Sound chip')
    label.append(choose)
    filters.append(label)
  }
  if(Object.keys(params).some(key=>key!=='sort' && key!=='page' && params[key])) {
    filters.append(link('Clear filters',hash({sort:params.sort})))
  }
  return filters
}
function listing(p) {
  const heading = p.q ? 'Search results for “'+p.q+'”' : p.games || p.composers || nesLabel('systems',p.systems) || nesLabel('chips',p.chips) ||
    p.companies || p.authors || (p.sort==='latest'?'Recent releases':'Top rated packs')
  root.append(el('h1',()=>p.q ? heading : groupLabel(p.games?'games':p.composers?'composers':'',heading)))
  const base = {...p,page:null}
  const active = Object.keys(sections).filter(k=>p[k])
  root.append(filtersFor(p))
  root.append(alphabet(p.letter,letter=>hash({...base,letter})))
  let albums = available.filter(a=>starts(a.game,p.letter) && active.every(k=>a.groups[k].includes(p[k])))
  if (p.systems || p.chips) albums=albums.filter(a=>matchingTracks(a,p).length)
  if (p.q) {
    const exact = p.q.length<=2 && albums.some(a=>normalize(a.game)===normalize(p.q))
    albums = albums.filter(a=>exact ? normalize(a.game)===normalize(p.q) : matchingTracks(a,p,findTracks(a,p.q)).length)
  }
  if (p.series) albums = albums.filter(a=>a.series?.includes(p.series))
  const showNES = p.systems===nesSystem || p.chips===nesApu ||
    /(?:^|\s)mapper[\s-]*666(?:$|\s)/.test(normalize(p.q || ''))
  const isMapperPack = a=>a.id===mapper666.expanded || a.id===mapper666.standard
  const pair = showNES ? albums.filter(isMapperPack) : []
  albums = listedPacks(albums,p,presets)
  if (pair.length===2 && albums.filter(isMapperPack).length===1)
    albums.splice(albums.findIndex(isMapperPack),1,...pair)
  const pages = Math.ceil(albums.length/pageSize)
  if (!pages) {
    root.append(el('p','No matching packs. Try another search or choose a different letter.','message'),link('View all packs','#/latest'))
    return
  }
  const page = Math.min(pages,Math.max(1,parseInt(p.page,10)||1))
  const start = (page-1)*pageSize, end = Math.min(albums.length,start+pageSize)
  const count = (showNES || (p.games && p.versions==='all') || albums.some(a=>a.part)?'Packs ':'Games ')+(start+1)+'–'+end+' of '+albums.length
  root.append(labelRow(count,'result-count'))
  if (pages>1) root.append(pagination(page,pages,base))
  const rows = el('div',null,'rows')
  for (const a of albums.slice(start,end)) {
    const scoped=p.systems && (p.systems!==catalogueSystem(a.platform) ||
      (msxSystem(p.systems) && a.groups.systems.length>1))
    const params=new URLSearchParams()
    if (scoped) params.set('systems',p.systems)
    if (p.chips) params.set('chips',p.chips)
    const matches=matchingTracks(a,p,p.q?findTracks(a,p.q):a.tracks)
    const row = summary(a,packUrl(a)+(params.size?'?'+params:''),p.chips || scoped ? matchingTracks(a,p) : a.tracks)
    if (matches.length && matches.length<a.tracks.length) {
      if (p.q) params.set('q',p.q)
      const result = link(()=>matches.length+' matching track'+(matches.length===1?'':'s')+' • '+gd3(matches[0],'title'),
        packUrl(a)+'?'+params,'matches')
      row.querySelector('.pack-info').append(result)
    }
    rows.append(row)
  }
  root.append(rows)
  if (pages>1) root.append(pagination(page,pages,base),el('p',count))
}

function stop() {
  generation++
  const old = playing
  playing = null
  if (old) {
    clearTimeout(old.retry)
    old.controller.abort()
    old.audio?.close()
    if (old.button) {
      old.button.replaceChildren(icon('play'))
      old.button.closest('tr')?.classList.remove('active')
      transport?.sync(null)
      transport?.reset()
    }
  }
  $('now').hidden = true
}
function checkAbort(signal) {
  if (signal?.aborted) throw new DOMException('Playback cancelled','AbortError')
}
async function loadSong(a, t, options, fileOverride=file) {
  if (fileOverride) {
    if (/\.zip$/i.test(fileOverride.name)) return readTrack(fileOverride,t.member,t.sha256,options)
    const bytes = await readVgm(fileOverride,t.sha256)
    return options.original ? new Uint8Array(await fileOverride.arrayBuffer()) : bytes
  }
  if (db.audio==='zip') return readRangeTrack('./audio/'+a.release.sha256+'.zip',a.release.size,t.member,t.sha256,options)
  if (db.audio==='vgz') {
    const ps2 = a.release.tag==='ps2-v1.01'
    const md = t.mdAudio===true && (a.platform==='Mega Drive' || a.platform==='32X')
    const remoteAudio = ps2 || md
    if (!/^[a-f0-9]{64}$/.test(t.sha256)) throw Error('Invalid VGZ reference')
    const path='audio/'+t.sha256+'.vgz'
    const sources=[]
    const moved=t.mediaSite===true
    const resource=t.pageEncoding==='vpk1' ? 'packed/'+t.sha256+'.bin' : path
    if (moved) {
      sources.push(['/Denjhang-VGMRips-Media/'+resource])
      if (!remoteAudio && /^[a-f0-9]{40}$/.test(db.mediaRevision)) {
        sources.push(['https://raw.githubusercontent.com/denjhang/Denjhang-VGMRips-Media/'+db.mediaRevision+'/'+resource])
      }
    } else if (!remoteAudio || t.onPages || t.pageEncoding==='vpk1') sources.push(['./'+resource])
    if (remoteAudio) {
      const repo='denjhang/Denjhang-VGMRips/'
      const raw='https://raw.githubusercontent.com/'+repo
      const revision=md ? db.mdRevision : db.ps2Revision
      if (/^[a-f0-9]{40}$/.test(revision)) sources.push([raw+revision+'/'+path])
      sources.push([raw+(md ? 'refs/heads/codex/md-audio/' : 'refs/heads/codex/ps2-audio/')+path])
      if (/^[a-f0-9]{40}$/.test(t.gitBlob)) {
        sources.push(['https://api.github.com/repos/'+repo+'git/blobs/'+t.gitBlob, {Accept:'application/vnd.github.raw+json'}])
      }
    }
    const failures=[]
    for (const [url,headers] of sources) {
      if (failures.length) options.progress?.('Trying backup '+failures.length+' of '+(sources.length-1)+'…')
      const controller=new AbortController()
      const abort=()=>controller.abort()
      checkAbort(options.signal)
      options.signal?.addEventListener('abort',abort,{once:true})
      // Keep the first attempt on Pages. A stalled mirror must not block the queue.
      const timeout=setTimeout(abort,md ? [8000,6000,4000,5000][failures.length] :
        a.collection==='naruto' ? (failures.length ? 18000 : 12000) :
        ps2 && !failures.length ? (moved ? 45000 : 12000) : 45000)
      try {
        const r=await fetch(url,{mode:url.startsWith('https://')?'cors':'same-origin',credentials:'omit',headers,
          cache:failures.length?'reload':'default',redirect:'error',signal:controller.signal})
        if (!r.ok) throw Error('HTTP '+r.status)
        const blob=await r.blob()
        options.progress?.('Verifying track…')
        const bytes=await readVgm(blob,t.sha256)
        checkAbort(options.signal)
        if (options.original && !url.includes('/packed/')) return new Uint8Array(await blob.arrayBuffer())
        return bytes
      } catch (error) {
        checkAbort(options.signal)
        failures.push(controller.signal.aborted?'timeout':error.message)
      } finally {
        clearTimeout(timeout)
        options.signal?.removeEventListener('abort',abort)
      }
    }
    throw Error('VGZ unavailable ('+failures.join(', ')+'). Reload or open the downloaded ZIP.')
  }
  throw new Error('Choose a local ZIP, VGM or VGZ for this pack first.')
}
// Keep the playback cursor independent of the current page. Browsing the
// catalogue detaches the controls, but leaves the decoder and queue running.
function status(text) {
  const {album:a,track:t,button,cursor}=playing
  playing.message=text
  if (button) return transport.status(t,text)
  const bar = $('now')
  bar.hidden = false
  bar.querySelector('img').src = a.images[0] || './mark.svg'
  bar.querySelector('a').href = cursor.url
  musicLabel(bar.querySelector('strong'),'text',()=>trackField(a,t,'game')+' • '+gd3(t,'title'))
  bar.querySelector('span').textContent = text
}
function syncPlayback() {
  if (!playing) return
  const {audio,button}=playing
  if (button) transport.sync(audio)
  else status(audio.paused ? 'Paused' : 'Now playing')
}
function attach() {
  if (!playing) return
  const {cursor,track,audio,registers,message}=playing
  const index=transport?.entries.findIndex(([,t])=>t===track) ?? -1
  const button=cursor.url===location.hash && index>=0 && root.querySelectorAll('tbody .listen:enabled')[index]
  playing.button=button || null
  if (button) {
    $('now').hidden=true
    button.closest('tr').classList.add('active')
    button.replaceChildren(icon('stop'))
    transport.status(track,message)
    if (audio) transport.bind(audio,registers)
  } else if (audio && !playing.retry) syncPlayback()
  else status(message)
}
async function downloadTrack(a,t,button) {
  button.disabled = true
  try {
    let data = await loadSong(a,t,{original:true})
    if (t.pageEncoding==='vpk1' && data[0]!==0x1f && typeof CompressionStream==='function') {
      const compressed = new Blob([data]).stream().pipeThrough(new CompressionStream('gzip'))
      data = new Uint8Array(await new Response(compressed).arrayBuffer())
    }
    // Range reads always use the original ZIP member, even after a title correction.
    const stem=t.member.split('/').pop().replace(/\.vg[zm]$/i,'')
    const named=stem.replace(/^(\d+ )unknown(?: (?:song|jingle|title|#)\s*\(?\d*\)?)?$/i,
      (_,number)=>number+t.title.replace(/[<>:"/\x5c|?*]/g,'-'))
    const name=named+(data[0]===0x1f ? '.vgz' : '.vgm')
    const url = URL.createObjectURL(new Blob([data],{type:'application/octet-stream'}))
    const anchor = el('a')
    anchor.href = url
    anchor.download = name
    anchor.click()
    setTimeout(()=>URL.revokeObjectURL(url),30000)
  } catch (e) {
    button.title=e.message
    if (!playing) transport?.status(t,e.message)
  } finally { button.disabled = false }
}
let context
function unlockOutput() {
  if (context && context.state!=='running' && context.state!=='closed') {
    try { context.resume().catch(()=>{}) } catch { /* startAudio handles blocked output */ }
  }
}
function toggleAudio(audio) {
  if (!audio.paused) return audio.pause()
  if (!playing?.element) unlockOutput()
  audio.play().catch(e=>{
    if (e.name==='AbortError' || playing?.audio!==audio) return
    status(e.name==='NotAllowedError' ? 'Allow sound for this site, then press Play.' : e.message)
  })
}
function advance(cursor,direction=1,follow=true) {
  const next=nextCursor(cursor,direction)
  const local=playing && playing.cursor===cursor ? playing.local : file
  const sameList=next.entries===cursor.entries
  if (db.audio==='none' && (!sameList || !local || !/\.zip$/i.test(local.name))) return stop()
  if (follow && next.url!==location.hash) {
    stop()
    // Avoid filling up browser history on long radio sessions.
    history.replaceState(history.state,'',next.url)
    route()
  }
  playTrack(next,true,sameList && local && /\.zip$/i.test(local.name) ? local : null)
}
async function playTrack(cursor,automatic=false,local=file) {
  const [a,t]=cursor.entries[cursor.index]
  if (!automatic && playing?.track===t && playing.button && playing.audio && !playing.retry) return toggleAudio(playing.audio)
  stop()
  const id = generation
  const controller = new AbortController()
  const {signal} = controller
  playing = {album:a,track:t,cursor,controller,local,message:'Loading track…'}
  attach()
  const failed = error=>{
    if (generation!==id || error?.name==='AbortError' || playing.retry) return
    const message=error?.message || 'Unable to play track'
    if (automatic && db.audio!=='none' && !local) {
      playing.retry=setTimeout(()=>{
        if (generation===id) advance(cursor,1,!!playing.button)
      },3000)
      status(message+' • Skipping…')
    } else {
      const attached=playing.button
      stop()
      if (attached) transport.status(t,message)
    }
  }
  try {
    let audio, registers
    // Unlock audio during the first click and reuse it across all packs.
    if (!context || context.state==='closed') {
      const Ctx = globalThis.AudioContext || globalThis.webkitAudioContext
      try { context = Ctx ? new Ctx() : null } catch { context=null }
    }
    unlockOutput()
    const progress=message=>{if (generation===id && !signal.aborted && message) status(message)}
    if (t.rendered) {
      const {createRecording}=await import('./rendered.js?v=1')
      checkAbort(signal)
      if (!context) throw Error('Enable Web Audio to play this recording.')
      audio=await createRecording(context,'./rendered/'+t.sha256+'.mp3',t,signal)
      if (signal.aborted) return audio.close()
      audio.onerror=failed
      // The recording uses an external wavetable. Read original register
      // commands only when its keyboard is opened.
      registers=()=>loadSong(a,t,{signal},local)
    } else {
      const [{createStream},bytes] = await Promise.all([
        import('./wasm/stream.js?v=scope-077032a555b2'),
        loadSong(a,t,{signal,progress},local).then(bytes=>{progress('Starting player…');return bytes})
      ])
      checkAbort(signal)
      registers=bytes
      if (context) audio=createStream(context,bytes,{onerror:failed,onstatus:progress})
    }
    async function startAudio(output,source) {
      playing.audio = output
      playing.registers = source
      output.volume = 0.65
      output.muted = muted
      output.onended = ()=>{
        if (generation===id && playing.audio===output) advance(cursor,1,!!playing.button)
      }
      output.onplay = output.onpause = output.onplaying = ()=>{
        if (generation===id && playing.audio===output) syncPlayback()
      }
      output.ontimeupdate = ()=>{
        if (generation===id && playing.audio===output && playing.button) transport.sync(output)
      }
      if (playing.button) transport.bind(output,source)
      await output.play()
    }
    if (audio) {
      try { return await startAudio(audio,registers) }
      catch (e) {
        checkAbort(signal)
        if (e.name!=='NotAllowedError') throw e
        if (t.rendered) return progress('Allow sound for this site, then press Play.')
      }
      // Some browsers leave resume() pending even during a user gesture.
      // Reuse the verified bytes without fetching another copy of the track.
      audio.close()
      playing.audio=null
    }
    progress('Web Audio suspended. Preparing standard playback…')
    const {createElementPlayer}=await import('./wasm/element.js?v=blocks-6fee424a99c7')
    checkAbort(signal)
    playing.element=true
    const element=createElementPlayer(registers,{onerror:failed,onstatus:progress})
    await startAudio(element,registers).catch(e=>{
      if (e.name!=='NotAllowedError') throw e
      progress('Press Play again to allow audio.')
    })
  } catch (e) { failed(e) }
}
function localFiles() {
  const input = el('input')
  input.type = 'file'
  input.accept = '.zip,.vgz,.vgm'
  input.hidden = true
  const group = el('div',null,'local-files')
  const choose = action('Open local file',()=>input.click(),null,'btn subtle')
  choose.prepend(icon('folder'))
  choose.title = 'Open a matching ZIP, VGM or VGZ in this browser. No uploads.'
  const clear = action('Clear',()=>{ stop(); file=null; input.value=''; show() })
  const label = el('small')
  function show() {
    clear.hidden = !file
    label.textContent = file?.name || (db.audio==='none' ? 'Select the matching ZIP or track to play it.' : '')
  }
  input.onchange = ()=>{
    if (!input.files[0]) return
    stop()
    file = input.files[0]
    show()
  }
  show()
  group.append(input,choose,label,clear)
  return group
}

function updateCount() {
  $('saved').textContent = saved.size ? String(saved.size) : ''
  save('playlist',[...saved])
}
function tracks(items, {inPlaylist=false, review=false, artist=false}={}) {
  const table = el('table',null,'tracks')
  table.createCaption().append(labelRow('Track list','track-heading'))
  let body = table.createTBody()
  let total=0, loops=0
  let section=''
  for (const [a,t] of items) {
    if (artist && !inPlaylist && t.section && t.section!==section) {
      if (body.rows.length) body=table.createTBody()
      section=t.section
      const header=el('th',section,'track-section')
      header.colSpan=4
      header.scope='rowgroup'
      body.insertRow().append(header)
    }
    total += t.samples
    loops += t.loop
    const row = body.insertRow()
    const cell = style=>{ const c=row.insertCell(); c.className=style; return c }
    const play = action(()=>'Play '+gd3(t,'title'),()=>transport.play(t),'play','listen')
    play.disabled = !canPlay(a,t)
    if (play.disabled) play.hidden=true
    cell('player').append(play)
    cell('num').textContent = t.number+'.'
    const title = cell('title')
    if (inPlaylist) title.append(link(()=>trackField(a,t,'game'),artist ? narutoUrl(a) : packUrl(a),'source'))
    const track = play.disabled ? el('span',()=>gd3(t,'title')) : action(()=>gd3(t,'title'),()=>play.click())
    const by = ()=>(t.creditRole ? t.creditRole+' · ' : '')+gd3(t,'credit')
    const chips=deviceLabels(t.chips).sort(sortChips)
    musicLabel(track,'title',()=>[gd3(t,'title'),trackField(a,t,'game'),by(),trackField(a,t,'system'),t.issue,t.section,
      chips.join(' + ')].filter(Boolean).join(' • '))
    title.append(track)
    if (artist && (t.issue || t.section))
      title.append(el('small',t.issue || chips.join(' + '),'source-info'))
    else if (a.mixedChips.size)
      for (const chip of chips) if (a.mixedChips.has(chipModel(chip)))
        title.append(el('small',chip,'track-chip'))
    const times = el('span',null,'time')
    title.append(times)
    times.append(duration(t.samples))
    if (t.loop) times.append(el('span',' + '+duration(t.loop)))
    if (publishedTrack.has(t)) {
      const note=el('small',t.repair.note+' ','track-credit')
      const compare=link('Listen to original',packUrl(a)+'?audio=published&track='+t.number)
      note.prepend(el('strong','Repair preview · '))
      note.append(compare)
      title.append(note)
    } else if (t.repair) {
      title.append(link('Listen to repair preview',packUrl(a)+'?track='+t.number,'matches'))
    }
    if (!inPlaylist && (t.creditRole || t.credit!==a.credit)) title.append(el('small',by,'track-credit'))
    const tools = cell('tools')
    if (db.player) {
      const download = action(()=>'Download VGZ • '+gd3(t,'title'),e=>downloadTrack(a,t,e.currentTarget),'download')
      tools.append(download)
    }
    const key = trackKey(a,t)
    const mark = action('',()=>{
      if (saved.has(key)) saved.delete(key)
      else saved.add(key)
      updateCount()
      if (inPlaylist && !review) route()
      else draw()
    })
    function draw() {
      const has = saved.has(key)
      mark.replaceChildren(icon(has?'check':'plus'))
      musicButton(mark,()=>(has?'Remove from playlist':'Add to playlist')+' • '+gd3(t,'title'))
      mark.setAttribute('aria-pressed',String(has))
    }
    draw()
    tools.append(mark)
  }
  const sum = table.createTFoot().insertRow()
  const label = sum.insertCell()
  label.colSpan = 2
  label.textContent = 'Total'
  sum.insertCell().textContent = duration(total)+(loops?' + '+duration(loops):'')
  sum.insertCell()
  return table
}

function repairsPage() {
  const albums=db.albums.filter(a=>a.tracks.some(t=>publishedTrack.has(t)))
    .sort((a,b)=>sort(a.game,b.game))
  const list=albums.flatMap(a=>a.tracks.filter(t=>publishedTrack.has(t)).map(t=>[a,t]))
  root.append(el('h1','Mega Drive repair previews'),
    el('p',list.length+' revised tracks from '+albums.length+' packs. Play or download each revision here. The original ZIPs are unchanged.','muted'))
  if (list.length) root.append(toolbar(list),tracks(list,{inPlaylist:true,review:true}))
}
function playlist() {
  root.append(el('h1','My playlist'))
  const list = [...saved].map(key=>library.get(key)).filter(Boolean)
  if (list.length) {
    root.append(el('p',list.length+(list.length===1?' track':' tracks')+' saved on this device.','muted'))
    const playable = list.filter(([a,t])=>canPlay(a,t))
    if (playable.length) root.append(toolbar(playable))
    root.append(tracks(list,{inPlaylist:true}))
    if (db.audio==='none') root.append(el('p','Open the pack to choose your local audio files.'))
  } else {
    root.append(el('p','Use the + button beside a track to save it on this device.','message'),link('Browse packs','#/latest'))
  }
}

let transport
function toolbar(entries) {
  let selected = 0
  const bar = el('section',null,'transport')
  let panel
  const mount = ()=>createChipPanel(bar,getData('dmg.open',true)!==false,value=>save('dmg.open',value),entries[selected][1],
    signal=>loadSong(...entries[selected],{signal}))
  const top = el('div',null,'transport-top')
  const line = el('strong',()=>gd3(entries[selected][1],'title'))
  const hint = el('small','0:00 / '+duration(playLength(entries[0][1])))
  const seek = el('input')
  seek.type='range'
  seek.min = '0'
  seek.max = '1000'
  seek.value = '0'
  seek.setAttribute('aria-label','Seek in track')
  seek.oninput = ()=>{
    if (playing?.button && playing.audio?.duration) playing.audio.currentTime = playing.audio.duration * seek.value/1000
  }
  const cursor=()=>({entries,index:selected,url:location.hash})
  const change = delta=>advance(cursor(),delta)
  const toggle = action('Play track',()=>{
    if (playing?.button && playing.audio && !playing.retry) return toggleAudio(playing.audio)
    playTrack(cursor())
  },'play','btn')
  const controls=el('div',null,'controls')
  function showMute() {
    sound.setAttribute('aria-pressed',String(muted))
    sound.title = muted ? 'Unmute' : 'Mute'
    sound.setAttribute('aria-label',sound.title)
  }
  const sound = action('Mute',()=>{
    muted = !muted
    if (playing?.audio) playing.audio.muted=muted
    showMute()
  },'sound','btn')
  showMute()
  controls.append(sound,action('Stop',stop,'stop','btn'),
    action('Previous track',()=>change(-1),'prev','btn'),action('Next track',()=>change(1),'next','btn'))
  function sync(audio) {
    panel?.sync()
    const moving = audio && !audio.paused
    toggle.replaceChildren(icon(moving?'pause':'play'))
    toggle.setAttribute('aria-label',moving?'Pause track':'Play track')
    toggle.title = moving?'Pause track':'Play track'
    const pct = audio?.duration ? audio.currentTime/audio.duration : 0
    seek.value = String(pct*1000)
    seek.style.setProperty('--pct',(pct*100)+'%')
    if (audio) {
      const clock = duration(Math.floor(audio.currentTime||0)*44100)+' / '+
        duration(audio.duration ? audio.duration*44100 : playLength(entries[selected][1]))
      hint.textContent = clock
      seek.setAttribute('aria-valuetext',clock)
      playing?.button.replaceChildren(icon(moving?'pause':'play'))
    }
  }
  transport={
    sync, entries,
    play(track) {
      const index=entries.findIndex(([,t])=>t===track)
      if (index>=0) playTrack({entries,index,url:location.hash})
    },
    dispose() { panel?.dispose() },
    reset() {
      panel?.bind(null,null)
      hint.textContent='0:00 / '+duration(playLength(entries[selected][1]))
    },
    status(t,text) {
      if (t) {
        selected = Math.max(0,entries.findIndex(([,entry])=>entry===t))
        musicLabel(line,'text',()=>gd3(t,'title'))
      }
      hint.textContent=text
    },
    bind(audio,registers) {
      if(registers) {
        panel ??= mount()
        panel.bind(audio,registers,entries[selected][1])
      } else if(panel) {
        panel.dispose()
        panel=null
      }
      sync(audio)
    }
  }
  top.append(toggle,line,hint,controls)
  bar.append(top,seek)
  if(db.audio!=='preview') panel=mount()
  return bar
}
function archiveCredit(a,i) {
  return a.imageCredits?.[i] || a.sources?.[i]?.[0]
}
function images(a,artist) {
  const pane=el('div',null,'slides')
  const count=a.images.length
  if (!count) {
    pane.append(bodyImage(a))
    return pane
  }
  const gallery=$('gallery')
  const photo=el('button',null,'photo')
  const caption=n=>a.imageCredits?.[n] ||
    (a.collection==='naruto' && a.sources?.length===count ? a.sources[n][0] : '')
  let i=0, picker, choose, prev, next
  function enlarge() {
    const image=gallery.querySelector('img')
    image.alt=photo.querySelector('img').alt
    image.src=a.images[i]
  }
  function show(n) {
    if (n<0 || n>=count) return
    i=n
    const image=bodyImage(a,a.images[i])
    const credit=caption(i) || (artist && archiveCredit(a,i))
    if (credit) musicLabel(image,'alt',()=>credit)
    photo.title=credit || 'View original image'
    photo.replaceChildren(image)
    if (picker) {
      prev.disabled=i===0
      next.disabled=i===count-1
      choose.selectedIndex=i
      choose.title=choose.children[i].textContent
      photo.setAttribute('aria-label','View image '+(i+1)+' of '+count)
      if (gallery.open && picker.parentNode===gallery) enlarge()
    }
  }
  function navigate(e) {
    if (e.target===choose || e.altKey || e.ctrlKey || e.metaKey) return
    if (e.key==='ArrowLeft' || e.key==='ArrowRight') {
      e.preventDefault()
      show(i+(e.key==='ArrowLeft'?-1:1))
    }
  }
  photo.onclick=()=>{
    enlarge()
    if (picker) {
      gallery.append(picker)
      gallery.onkeydown=navigate
      gallery.onclose=()=>{
        pane.append(picker)
        gallery.onkeydown=gallery.onclose=null
      }
    }
    gallery.showModal()
  }
  pane.append(photo)
  if (count>1) {
    pane.classList.add('multi-slide')
    picker=el('div',null,'image-picker')
    choose=el('select')
    choose.setAttribute('aria-label','Choose image')
    for (const n of a.images.keys()) {
      const label=caption(n) || 'Image'
      choose.append(el('option',(n+1)+'/'+count+' · '+label))
    }
    choose.onchange=()=>show(choose.selectedIndex)
    prev=action('Previous image',()=>show(i-1),'up')
    next=action('Next image',()=>show(i+1),'down')
    picker.append(prev,choose,next)
    pane.append(picker)
    pane.onkeydown=navigate
  } else {
    pane.classList.add('single-slide')
    if(a.screenCredit) {
      const {source,caption}=a.screenCredit
      const label=source ? link(caption,source) : el('span',caption)
      label.className='screen-credit'
      pane.append(label)
    }
  }
  show(0)
  return pane
}
function sidebar(a,artist) {
  const side = el('aside')
  side.append(images(a,artist),rating(a))
  const downs = a.release.download_count
  side.append(el('div',(downs!=null ? downloadCount(downs)+' • ' : '')+countLabel(a)+' • '+size(a.release.size),'stats'))
  side.append(el('div','Pack '+a.version,'stats'))
  const buttons=el('div',null,'pack-links')
  const zip=link(a.replacedBy?'Archived ZIP':'Download',a.release.url,'btn')
  zip.prepend(icon('download'))
  zip.title = 'Download pack '+a.version+' • '+siteReleaseTag(a.release)+' • '+a.release.name
  const version=link(siteReleaseTag(a.release),releasePage(a.release),'btn')
  version.title=a.release.tag==='naruto archive'?'Browse the naruto archive':'View GitHub release'
  buttons.append(zip,version,action('Copy link', async e=>{
    const b=e.currentTarget
    try{await navigator.clipboard.writeText(location.href);b.textContent='Copied'}catch{b.textContent='Use address bar'}
    setTimeout(()=>{b.textContent='Copy link'},2500)
  },null,'btn subtle'))
  side.append(buttons)
  if(a.qr) {
    const qr=link('',a.release.url,'qr')
    const img=el('img')
    img.alt='Scan to download the ZIP'
    img.src=a.qr
    qr.append(img)
    side.append(qr)
  }
  if(a.notes) side.append(el('pre',a.notes,'notes'))
  return side
}
function catalogueNotes(a) {
  const box=el('section',null,'catalogue-notes')
  if (a.attribution) box.append(el('p',a.attribution))
  if (a.sources?.length) {
    const refs=el('div',null,'references')
    for (const [label,url] of a.sources) refs.append(link(label,url))
    box.append(refs)
  }
  return box
}

function revisionRow(item,selected) {
  const {asset,version,author,role,status,recording,recordingCredit}=item
  const row=el('li',null,'revision')
  const info=el('div')
  const badge=el('span',status,'revision-state '+status.toLowerCase())
  const label=(recording?.replacedBy ? recording.variant+' · ' : '')+'Pack '+version
  if (recording===selected) {
    row.setAttribute('aria-current','page')
    info.append(el('strong',label),badge,el('small','Viewing'))
  } else if (recording) {
    const url=packUrl(recording)+(recording.replacedBy?'?archive=1':'')
    info.append(link(label,url),badge,el('small',countLabel(recording)))
  } else info.append(el('strong',label),badge)
  const who=el('div',(role || 'Pack author')+' · '+author,'revision-by')
  if (recordingCredit) who.append(el('div','Recording · '+recordingCredit))
  info.append(who)
  const batch=el('div',null,'revision-batch')
  batch.append(link(siteReleaseTag(asset),releasePage(asset)))
  const zip=link('ZIP · '+size(asset.size),asset.url,'revision-zip')
  zip.prepend(icon('download'))
  zip.title=asset.name+' • SHA-256 '+asset.sha256
  zip.setAttribute('aria-label','Download '+asset.name+' from '+siteReleaseTag(asset))
  row.append(info,batch,zip)
  return row
}

function treePanel(a,open) {
  const {platforms,total}=versionTree(a)
  const panel=el('details',null,'version-tree')
  panel.open=open
  const toggle=el('summary','Version tree')
  toggle.append(el('span',a.family.length+' edition'+(a.family.length===1?'':'s')+' · '+total+' ZIP'+(total===1?'':'s')))
  panel.append(toggle,el('h2',()=>gd3(a,'game')))
  for (const [system,editions] of platforms) {
    const section=el('section',null,'tree-platform')
    section.append(el('h3',system))
    for (const {pack:b,revisions} of editions) {
      const branch=el('div',null,'tree-branch')
      const name=b.part?'Part '+b.part:b.variant
      const title=el('h4')
      const chips=b.devices.join(' + ')
      const hardware=b.hardware==='YM3438' && chips==='YM2612' ? 'YM3438 · YM2612 in VGM' : chips
      title.append(b===a?el('strong',name):link(name,packUrl(b)),el('small',hardware))
      const list=el('ol')
      for (const revision of revisions) list.append(revisionRow(revision,a))
      branch.append(title,list)
      section.append(branch)
    }
    panel.append(section)
  }
  return panel
}

function pack(a,p,artist=false) {
  current=a
  if (!artist) editionNav(a)
  if (artist) {
    const nav=el('nav',null,'artist-nav')
    nav.setAttribute('aria-label','naruto archive')
    nav.append(link('‹  naruto archive','#/naruto','artist-back'),link('Standard pack',packUrl(a)))
    root.append(nav)
  }
  const view=el('article',null,'pack-page')
  const left=el('section',null,'primary')
  const heading=el('h1',()=>packLabel(a),'pixel')
  musicLabel(heading,'title',()=>[gd3(a,'title'),gd3(a,'game'),a.hardware].filter(Boolean).filter((v,i,all)=>all.indexOf(v)===i).join(' • '))
  left.append(heading)
  const matched = matchingTracks(a,p,p.q?findTracks(a,p.q):a.tracks)
  const revised=a.tracks.filter(t=>publishedTrack.has(t))
  const original=p.audio==='published' && revised.length>0
  const selected=revised.find(t=>t.number===p.track && matched.includes(t))
  let entries=selected ? [selected] : matched
  if (original) entries=entries.map(t=>publishedTrack.get(t) || t)
  if (revised.length) {
    const note=el('p',original ? 'Playing the original release. ' :
      'Repair previews available for '+revised.length+(revised.length===1?' track. ':' tracks. '),'muted')
    const params=new URLSearchParams(p)
    if (original) params.delete('audio')
    else params.set('audio','published')
    const query=params.toString()
    note.append(link(original?'Use repair previews':'Use original tracks',packUrl(a)+(query?'?'+query:'')),
      ' · ',link('All repair previews','#/repairs'),' · ZIP contains the original release.')
    left.append(note)
  }
  const playable = entries.filter(t=>canPlay(a,t)).map(t=>[a,t])
  if(playable.length) {
    view.classList.add('with-dmg')
    left.append(toolbar(playable))
  }
  else if(!entries.length) left.append(el('p','No matching tracks.','message'))
  else if(db.player) left.append(el('p','This build requires the YRW801 sample ROM.'))
  left.append(metadata(a,true,entries))
  if (a.attribution || a.sources?.length) left.append(catalogueNotes(a))
  if(a.replacedBy) {
    left.append(link('Archived recording • Open the latest pack',packUrl(a.replacedBy),'matches'))
  } else if(a.family.length>1) {
    const versions = el('nav',null,'versions')
    versions.append('Other versions ')
    for(const b of a.family) if(b!==a) versions.append(link(b.part?'Part '+b.part:systemName(b),packUrl(b),'tag'))
    left.append(versions)
  }
  left.append(treePanel(a,p.tree==='1'))
  if(entries.length!==a.tracks.length) left.append(link('Show all '+a.tracks.length+' tracks',packUrl(a)+(original?'?audio=published':''),'matches'))
  if (entries.length) left.append(tracks(entries.map(t=>[a,t]),{artist}))
  if(db.player && !db.webCore) left.append(localFiles())
  if(a.packageHistory) left.append(el('h2','Pack history'),el('pre',a.packageHistory,'changes'))
  const data=el('details',null,'verification')
  data.append(el('summary','Pack information and checksum'),el('p',a.release.name),
    el('p',()=>[gd3(a,'system'),a.hardware].filter(Boolean).join(' • ')),el('code','SHA-256 '+a.release.sha256))
  left.append(data)
  view.append(left,sidebar(a,artist))
  root.append(view)
}
function about() {
  const page=el('article',null,'about')
  page.append(el('h1','About & Contact','pixel'),
    el('p',"Denjhang's VGMRIPS is a collection of video game music and sound effects maintained by Denjhang Liu. Browse by system or sound chip, compare arrangements, and play complete tracks in your browser."),
    el('p','For corrections, please include a link to the pack and the track number.'))
  function section(title,items) {
    const list=el('ul')
    for (const [name,text,url] of items) {
      const li=el('li')
      li.append(el('strong',name),link(text,url))
      list.append(li)
    }
    page.append(el('h2',title),list)
  }
  const email='ltj825152013@gmail.com'
  section('Get in touch',[
    ['Email',email,'mailto:'+email],
    ['Store email','denjhang@foxmail.com','mailto:denjhang@foxmail.com'],
    ['GitHub','denjhang','https://github.com/denjhang'],
    ['X / Twitter','@tzvyrkn734834','https://x.com/tzvyrkn734834'],
    ['Facebook','Denjhang Liu','https://www.facebook.com/share/1Ci59zhM5s/?mibextid=wwXIfr'],
    ['Discord','Join the Discord community','https://discord.gg/RF3QfPfP'],
    ['Bilibili','UID 623253809','https://space.bilibili.com/623253809'],
    ['Bilibili','UID 1717598','https://space.bilibili.com/1717598'],
    ['YouTube','@denjhang316','https://www.youtube.com/@denjhang316'],
    ['Hackaday.io','denjhang','https://hackaday.io/denjhang'],
    ['MSX Resource Center','denjhang','https://www.msx.org/users/denjhang']
  ])
  section('Retro hardware & stores',[
    ['Official store',"Denjhang's Retro Hardware",'https://denjhang.com/'],
    ['Tindie','denjhang','https://www.tindie.com/stores/denjhang/'],
    ['Lectronz','denjhang','https://lectronz.com/stores/denjhang'],
    ['Big Cartel',"Denjhang's Retro Hardware",'https://denjhang.bigcartel.com/products']
  ])
  page.append(el('h2','About the archive'),
    el('p','The player plays each intro once and each marked loop twice. Tracks without loops play once. After the last track, playback continues with the next top-rated pack and wraps back to the first pack. Press Stop to end playback.'),
    el('p',"The initial scores are Denjhang's ratings. Your own ratings and playlist are saved in this browser. No account is required. Select your current score again to remove it."),
    el('p','Original packs are available from GitHub Releases. Track order follows each pack’s M3U playlist. Credits come from the pack notes and GD3 tags.'))
  page.append(el('h2','Channel keyboards'),
    el('p','Select a chip to inspect it, or choose All to compare devices. Registers shows the settings of each voice. PAN shows routing or left and right gain. VOL estimates activity from the channel controls. SCOPE shows each voice before the stereo mix, scaled to fit.'),
    el('p','Tap S on any number of channels to hear them together, even across chips. Tap S again to remove a channel. Clearing the last solo restores your mutes. Tap M to mute a channel or Reset mix to clear all selections. Oscilloscope shows the channels together. The envelope cursor follows the active phase where supported. On YMZ280B, ENV shows the peak output of each voice over the last 0.8 seconds. Other sample channels without an envelope show volume writes. Stereo recordings have a fixed mix.'),
    el('p','Studio opens on the full arrangement. Tap a track, then Piano Roll to open its notes. Drag the divider to resize, drag either view to pan or use the zoom buttons. Follow returns to playback. Auto estimates tempo and beat alignment from note attacks. Set BPM or a fixed step to override it. Bars estimate pitch and duration from register states sampled 60 times a second. Very short hits and repeated notes of the same pitch can merge or be missed.'),
    el('p','Sample keys show relative playback speed. Noise keys indicate the clock setting. DAC and drum sounds without pitch controls have no note label. SCSP slots routed through the DSP show the input to the effect.'))
  if (db.webCore) section('Player & credits',[
    ['Channel keyboards','MDPlayer artwork and source credits','./mdplayer/NOTICE.txt'],
    ['libvgm','Source code and build instructions','./wasm/source.zip'],
    ['Licenses','Player and emulation cores','./wasm/NOTICE.txt'],
    ['Player wrapper','MIT license','./wasm/LICENSE.txt'],
    ['Press Start 2P','Font license','./PressStart2P-LICENSE.txt']
  ])
  page.append(link('Browse all packs','#/latest'))
  root.append(page)
}
function route() {
  if (playing && playing.track.repair && playing.cursor.url!==location.hash &&
      (location.hash.startsWith(packUrl(playing.album)+'?') || location.hash===packUrl(playing.album))) stop()
  if (playing) playing.button=null
  transport?.dispose()
  current=null
  file=null
  transport=null
  $('browse').open=false
  const [path,query]=location.hash.slice(1).split('?')
  const [,key,id]=path.split('/')
  const p=Object.fromEntries(new URLSearchParams(query))
  // URLSearchParams treats a literal + as a space in hand-typed MSX2+ links.
  for (const key of ['systems','q']) {
    if (/^msx2 $/i.test(p[key]) && new RegExp('(?:^|&)'+key+'=msx2[+](?:&|$)','i').test(query))
      p[key]='MSX2+'
  }
  if (p.systems) p.systems=isNesSystem(p.systems) ? nesSystem : catalogueSystem(p.systems)
  if ((!p.systems || p.systems===nesSystem) && isNesSystem(p.q)) {
    p.systems=nesSystem
    delete p.q
  }
  // Exact chip names select all APU recordings, including expansions.
  // Keep compound queries in the regular title and track search.
  if (p.chips && isNesApu(p.chips)) p.chips=nesApu
  if ((!p.chips || p.chips===nesApu) && isNesApu(p.q)) {
    p.chips=nesApu
    delete p.q
  }
  if (!p.systems && msxSystem(p.q)) {
    p.systems=msxSystem(p.q)
    delete p.q
  }
  if (p.chips || p.q) {
    const chip=chipQuery(p.chips || p.q, unique(available.flatMap(a=>a.groups.chips)))
    if (chip && !p.chips) delete p.q
    if (chip || p.chips) p.chips=chip || chipLabel(p.chips)
  }
  $('query').value=p.q||''
  root.replaceChildren()
  try {
    if (key && !['latest','about','repairs','naruto','mdpc','updates','enhanced'].includes(key))
      root.append(filtersFor(key==='pack' && (p.systems || p.chips) ? {systems:p.systems,chips:p.chips} : {}))
    if (key==='about') about()
    else if (key==='updates') updates()
    else if (key==='mdpc') mdpcArchive()
    else if (key==='enhanced') enhancedPage()
    else if (Object.hasOwn(sections,key)) directory(key,p)
    else if (key==='repairs') repairsPage()
    else if (key==='naruto' && id) {
      const album=db.albums.find(a=>a.collection==='naruto' && a.id===decodeURIComponent(id))
      if (!album) throw new Error('No matching archive album.')
      pack(album,p,true)
    } else if (key==='naruto') narutoArchive()
    else if (key==='playlist') playlist()
    else if (key==='pack'||(path && !path.startsWith('/'))) {
      const album=db.albums.find(a=>a.id===decodeURIComponent(id||path))
      if (!album) throw new Error('No matching pack.')
      pack(p.archive==='1' ? album : (album.replacedBy || album),p)
    } else listing(p)
    document.title = root.querySelector('h1').textContent+" • Denjhang's VGMRIPS"
  } catch(e) {
    root.replaceChildren(el('p',e.message,'message'),link('Back to latest packs','#/latest'))
  }
  if (!root.contains(labelMenu)) $('label-fallback').append(labelMenu)
  attach()
  const tree=root.querySelector('.version-tree[open]')
  if (tree) tree.scrollIntoView({block:'start'})
  else window.scrollTo(0,0)
}
async function start() {
  const r=await fetch('./index.json?v=naruto-28589ee377e1',{cache:'no-cache'})
  if(!r.ok) throw new Error('Pack index not found')
  db=await r.json()
  presets=await fetch('./ratings.json?v=gbc1').then(response=>response.json()).catch(()=>({}))
  ratings=readRatings()
  db.albums.forEach(prepare)
  db.albums.sort((a,b)=>b.release.published_at.localeCompare(a.release.published_at)||sort(a.game,b.game))
  available=currentPacks(db.albums)
  nextCursor=createQueue(listedPacks(available,{},presets),canPlay)
  for(const key of saved) if(!library.has(key)) saved.delete(key)
  $('totals').textContent=unique(db.albums.map(a=>a.game)).length+' games • '+db.albums.length+' packs • '+
    fmt(library.size)+' tracks • '+unique(db.albums.flatMap(a=>a.groups.systems)).length+' systems'
  updateCount()
  $('searchForm').onsubmit=e=>{
    e.preventDefault()
    location.hash=hash({q:$('query').value.trim()})
  }
  $('random').onclick=()=>{
    const choices=latestPerGame(available).filter(a=>a.game!==current?.game)
    location.hash=packUrl(choices[Math.floor(Math.random()*choices.length)])
  }
  $('now').querySelector('button').onclick=stop
  const gallery=$('gallery')
  gallery.querySelector('button').onclick=()=>gallery.close()
  gallery.onclick=e=>{if(e.target===gallery)gallery.close()}
  window.onhashchange=route
  route()
}
const browse=$('browse')
document.addEventListener('click',e=>{
  if(!browse.contains(e.target)) browse.open=false
})
browse.addEventListener('click',e=>{
  const a=e.target.closest('a')
  if (!a || e.defaultPrevented) return
  // A link to the current page emits no hashchange.
  if (a.href===location.href) window.scrollTo(0,0)
  setTimeout(()=>{browse.open=false},0)
})
document.addEventListener('keydown',e=>{
  if(e.key==='Escape' && browse.open) {
    browse.open=false
    browse.querySelector('summary').focus()
  }
})
start().catch(e=>{root.textContent='Could not load the archive. '+e.message})
