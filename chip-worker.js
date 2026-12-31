import {createChipState} from './chip-state.js?v=mix-1'
import {studioPage} from './chip-studio.js?v=mix-1'
let state,lookahead,bytes,page
self.onmessage=({data})=>{
  try {
    if(data.bytes) {
      bytes=data.bytes
      state=createChipState(bytes)
      page=lookahead=null
    }
    const {sample,span}=data
    const result={sample,frames:state.at(sample)}
    if(span) {
      // Keep future reads off the live decoder so the next frame never rewinds it.
      if(!lookahead) lookahead=createChipState(bytes)
      const t=Math.min(sample,Math.max(0,state.total-1))
      if(!page || span!==page.span || t<page.start || t>=page.end) {
        page=studioPage(lookahead,t,span)
        result.page=page
      } else if(data.forcePage) result.page=page
    } else page=lookahead=null
    self.postMessage(result)
  } catch (err) { self.postMessage({error:err.message}) }
}
