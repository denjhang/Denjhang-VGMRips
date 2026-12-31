import {createChipState} from './chip-state.js'
let state
self.onmessage=({data})=>{
  try {
    if(data.bytes) state=createChipState(data.bytes)
    self.postMessage({sample:data.sample,frames:state.at(data.sample)})
  } catch (err) { self.postMessage({error:err.message}) }
}
