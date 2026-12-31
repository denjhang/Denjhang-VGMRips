import {createChipState} from './chip-state.js?v=studio-2'
import {studioPage} from './chip-studio.js?v=studio-2'

// Half a second is exactly 30 analysis frames. Keeping that grid independent
// of zoom and pan avoids shifting note attacks when the viewport moves.
const block=22050,margin=block/2,limit=64
const chunks=new Map()
let state,lookahead,bytes,page
function clearStudio() {
  page=lookahead=null
  chunks.clear()
}
function readBlock(start) {
  let part=chunks.get(start)
  if(part) chunks.delete(start)
  else part=studioPage(lookahead,start,block)
  chunks.set(start,part)
  if(chunks.size>limit) chunks.delete(chunks.keys().next().value)
  return part
}
function joinBlocks(start,stop,total) {
  const end=Math.min(total,stop)
  const lanes=state.layout.flatMap(d=>Array.from({length:d.count},()=>[]))
  for(let pos=start;pos<end;pos+=block) {
    const part=readBlock(pos)
    const offset=pos-start
    for(const [index,events] of part.lanes.entries()) {
      const lane=lanes[index]
      for(const e of events) {
        const prev=lane[lane.length-1]
        // Never extend the cached event itself. The next window may contain
        // its first block only, or start in the middle of a sustained note.
        if(prev && prev.key===e.key && prev.end===offset+e.start) prev.end=offset+e.end
        else lane.push({...e,start:offset+e.start,end:offset+e.end})
      }
    }
  }
  return {start,span:stop-start,end,lanes,total}
}

self.onmessage=({data})=>{
  try {
    if(data.bytes) {
      clearStudio()
      bytes=data.bytes
      state=createChipState(bytes)
    }
    const {sample,span}=data
    const {total}=state
    const result={sample,frames:state.at(sample),total}
    if(span) {
      // Keep future reads off the live decoder so the next frame never rewinds it.
      if(!lookahead) lookahead=createChipState(bytes)
      const t=Math.max(0,Math.min(sample,total-1))
      const prior=page
      if(!('viewStart' in data)) {
        // Older clients expect an exact, unpadded page at the playback head.
        if(!page || page.total!=null || span!==page.span || t<page.start || t>=page.end)
          page=studioPage(lookahead,t,span)
      } else {
        // At most 27 blocks per window, even after a long seek.
        const width=Math.min(529200,Math.max(4410,Math.round(span)))
        const left=Number.isFinite(data.viewStart)
          ? Math.max(0,Math.min(Math.floor(data.viewStart),total-width))
          : Math.floor(t/width)*width
        const start=Math.max(0,Math.floor((left-margin)/block)*block)
        const stop=Math.ceil((left+width+margin)/block)*block
        if(!page || page.total==null || start!==page.start || stop!==page.start+page.span)
          page=joinBlocks(start,stop,total)
      }
      if(page!==prior || data.forcePage) result.page=page
    } else clearStudio()
    self.postMessage(result)
  } catch (err) { self.postMessage({error:err.message}) }
}
