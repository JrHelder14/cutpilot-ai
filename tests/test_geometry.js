const assert=require('node:assert/strict');
const {normalizedPoint}=require('../static/geometry.js');
for(const [width,height] of [[1280,720],[640,360],[360,640],[1920,1080]]) {
    const rect={left:42,top:25,width,height};
    assert.deepEqual(normalizedPoint(42+width*.25,25+height*.75,rect),[.25,.75]);
    assert.deepEqual(normalizedPoint(0,25+height*2,rect),[0,1]);
}
assert.throws(()=>normalizedPoint(0,0,{left:0,top:0,width:0,height:10}));
console.log('Mapeamento de coordenadas: OK');
