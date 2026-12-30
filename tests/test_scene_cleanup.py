import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_lh import EDITOR_CODE


class TemporaryInstanceTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "requires Node")
    def test_scene_ownership(self):
        script = EDITOR_CODE.replace("export async", "async") + """
const assert = require('node:assert/strict');
(async () => {
  const root = {};
  const keep = {name:'Root_3',parent:root};
  const concurrent = {name:'Root',parent:root};
  const active = new Set([keep]);
  let mode;
  const scene = {
    rootNode2D:root,
    createNode() {return {name:'Root',id:1};},
    addNode(parent,child) {child.parent=parent;active.add(child);},
    syncNode() {if(mode==='sync') throw Error('sync');},
    deleteNode(n) {assert(active.delete(n)); n.parent=null;},
    createPrefab() {
      if(mode==='fail') throw Error('fail');
      if(mode==='null') return null;
      const top = [...active].find(x=>x.id===1);
      if(mode==='same') return {asset:{},newNode:top};
      if(mode==='replace') this.deleteNode(top);
      const newNode={name:'Root'};
      this.addNode(root,newNode);
      this.addNode(root,concurrent);
      return {asset:{file:'Demo.lh'},newNode};
    }
  };
  global.Editor={sceneManager:{activeScene:scene}};
  for(mode of ['sync','fail','null','same','replace','both']){
    const result=await main({tree:{type:'Box',props:{}}});
    assert.equal(!!result.ok,['same','replace','both'].includes(mode));
    assert.deepEqual([...active],['replace','both'].includes(mode)?[keep,concurrent]:[keep]);
  }
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        subprocess.run(["node","-"],input=script,text=True,encoding="utf8",check=True)
