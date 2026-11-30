'use strict';
const assert = require('node:assert/strict');
const {roomLabelBounds} = require('../floorplan.js');
assert.deepEqual(roomLabelBounds([[0,0],[4,0],[4,4],[0,4]]), {x:2,y:2,width:4,height:4});
assert.deepEqual(roomLabelBounds([[0,0],[4,0],[4,2],[4,4],[0,4]]), {x:2,y:2,width:4,height:4});
assert.deepEqual(roomLabelBounds([[0,0],[4,0],[4,1],[1,1],[1,4],[0,4]]), {x:2,y:.5,width:4,height:1});
assert.deepEqual(roomLabelBounds([[4,1],[4,0],[0,0],[0,4],[1,4],[1,1]]), {x:2,y:.5,width:4,height:1});
console.log('Floorplan label geometry: OK');
