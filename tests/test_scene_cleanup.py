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
  const original={sceneId:'user',rootNode2D:{children:[{name:'Root'}]},history:{count:12}};
  const sm={
    sceneReady:true, activeScene:original, _scenes:{user:original},
    async openScene(key, asset){
      assert.equal(asset,null);
      const root={children:[]};
      this.activeScene=this._scenes[key]={
        sceneId:key,rootNode2D:root,
        createNode(){assert.equal(sm.activeScene,this);return {id:1};},
        addNode(parent,n){n.parent=parent;parent.children.push(n);},
        syncNode(){if(mode==='sync') throw Error('sync');},
        deleteNode(n){assert.equal(n.parent,root);root.children.splice(root.children.indexOf(n),1);n.parent=null;},
        createPrefab(){
          assert.equal(sm.activeScene,this);
          if(mode==='fail')throw Error('fail');
          if(mode==='null')return null;
          const top=root.children[0];
          if(mode==='same')return {asset:{},newNode:top};
          if(mode!=='both')this.deleteNode(top);
          const newNode={name:'Root'};
          this.addNode(root,newNode);
          return {asset:{file:'Demo.lh'},newNode};
        }
      };
      if(mode==='open')throw Error('open');
    },
    async setActiveScene(id){this.activeScene=this._scenes[id];},
    async closeScene(id){
      assert.notEqual(id,'user');
      assert.equal(this.activeScene,original);
      assert.deepEqual(this._scenes[id].rootNode2D.children,[]);
      delete this._scenes[id];
    }
  };
  global.Editor={sceneManager:sm};
  let mode;
  const args={tree:{type:'Box',props:{}}};
  for(mode of ['sync','fail','null','same','replace','both','open']){
    if(mode==='open')await assert.rejects(main(args),/open/);
    else assert.equal(!!(await main(args)).ok,['same','replace','both'].includes(mode));
    assert.equal(sm.activeScene,original);
    assert.deepEqual(Object.keys(sm._scenes),['user']);
    assert.deepEqual(original.rootNode2D.children,[{name:'Root'}]);
    assert.equal(original.history.count,12);
  }
  sm.sceneReady=false;
  await assert.rejects(main(args),/No editable scene/);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        subprocess.run(["node","-"],input=script,text=True,encoding="utf8",check=True)
