/* Browser camera flow with a simulated DOM; no camera or HTTP server required. */
'use strict';
var assert = require('assert'), fs = require('fs'), vm = require('vm');
var nodes = {}, requests = [], listeners = {}, stopped = 0, constraints;
function node(id) {
  if (!nodes[id]) { nodes[id] = {value:'0',hidden:true,textContent:'',getAttribute:function () {return 'photo';},play:function () {return Promise.resolve();}}; }
  return nodes[id];
}
var photo = node('photo-button');
var context = {
  document:{hidden:false,getElementById:node,querySelectorAll:function (selector) {return selector === '[data-image-action]' ? [photo] : [];},addEventListener:function (event,fn) {listeners[event]=fn;},createElement:function () {return {getContext:function () {return {drawImage:function (image) {assert.strictEqual(image,node('viewfinder'));}};},toDataURL:function () {return 'data:image/jpeg;base64,/9j/AA==';}};}},
  window:{setInterval:function () {},addEventListener:function (event,fn) {listeners[event]=fn;}},
  navigator:{mediaDevices:{getUserMedia:function (options) {constraints=options;return Promise.resolve({getTracks:function () {return [{stop:function () {stopped++;}}];}});}}},
  XMLHttpRequest:function () {var request=this;this.open=function (method,path) {request.path=path;};this.setRequestHeader=function () {};this.send=function (body) {requests.push({path:request.path,body:body});};},
  FileReader:function () {}, console:console
};
vm.runInNewContext(fs.readFileSync('web/app.js','utf8'),context);
(async function () {
  photo.onclick(); // First click opens viewfinder; no blind Termux photograph.
  await Promise.resolve();
  assert.strictEqual(constraints.audio,false);
  assert.strictEqual(constraints.video.facingMode.ideal,'environment');
  assert.strictEqual(node('viewfinder').hidden,false);
  assert.strictEqual(requests.some(function (r) {return r.path === '/api/camera/action';}),false);
  node('viewfinder').videoWidth=640;node('viewfinder').videoHeight=480;
  photo.onclick();
  var upload=requests.filter(function (r) {return r.path === '/api/camera/upload';})[0];
  assert.strictEqual(JSON.parse(upload.body).image,'/9j/AA==');
  listeners.pagehide();assert.strictEqual(stopped,1);
  assert.strictEqual(node('viewfinder').srcObject,null);
  // A request resolved after closing must release its camera immediately.
  node('preview-start').onclick();node('preview-stop').onclick();
  await Promise.resolve();assert.strictEqual(stopped,2);
  console.log('Camera preview, exact frame upload and camera release: OK');
}()).catch(function (error) {console.error(error);process.exitCode=1;});
