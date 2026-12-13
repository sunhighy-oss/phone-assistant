(function () {
  'use strict';
  var token = '', busyPoll = false, lastTasks = '', drafts = {};
  function el(id) { return document.getElementById(id); }
  function api(path, data, callback) {
    var xhr = new XMLHttpRequest();
    xhr.open(data ? 'POST' : 'GET', path, true);
    xhr.timeout = 12000;
    if (data) { xhr.setRequestHeader('Content-Type', 'application/json'); xhr.setRequestHeader('X-Assistant-Token', token); }
    xhr.onload = function () {
      var result;
      try { result = JSON.parse(xhr.responseText); } catch (e) { callback('服务器响应格式错误'); return; }
      callback(xhr.status >= 200 && xhr.status < 300 ? null : (result.error || '请求失败'), result);
    };
    xhr.onerror = function () { callback('无法连接后台，请从 App 或手机启动入口启动'); };
    xhr.ontimeout = function () { callback('请求超时，后台可能正在忙'); };
    xhr.send(data ? JSON.stringify(data) : null);
  }
  function command(text, mode) {
    el('message').textContent = '';
    api('/api/command', { text: text, mode: mode || 'text' }, function (error) {
      if (error) { el('message').textContent = error; } else { el('command').value = ''; poll(); }
    });
  }
  function addText(parent, tag, text, className) {
    var node = document.createElement(tag); node.textContent = text;
    if (className) { node.className = className; } parent.appendChild(node); return node;
  }
  function actionResult(error) { el('message').textContent = error || ''; poll(); }
  function selectMusic(source, choice) { api('/api/music/select', {source:source,choice:choice}, actionResult); }
  var cameraStream = null, cameraGeneration = 0, frontCamera = false, selectedPhoto = null;
  function stopPreview() {
    cameraGeneration += 1;
    if (cameraStream) { cameraStream.getTracks().forEach(function (track) { track.stop(); }); }
    cameraStream = null; el('viewfinder').srcObject = null; el('viewfinder').hidden = true;
    el('preview-status').textContent = '取景已关闭';
  }
  function startPreview() {
    stopPreview(); selectedPhoto = null; el('selected-photo').hidden = true;
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      el('preview-status').textContent = '当前浏览器不支持实时取景，请使用下方系统相机入口，或在手机 Chrome 中打开本机页面。'; return;
    }
    var generation = cameraGeneration;
    el('preview-status').textContent = '正在申请摄像头权限…';
    navigator.mediaDevices.getUserMedia({audio:false,video:{facingMode:{ideal:frontCamera ? 'user' : 'environment'},width:{ideal:1280},height:{ideal:720}}}).then(function (stream) {
      if (generation !== cameraGeneration) { stream.getTracks().forEach(function (track) { track.stop(); }); return; }
      cameraStream = stream;
      var video = el('viewfinder'); video.srcObject = stream; video.hidden = false;
      var playing = video.play(); if (playing && playing.catch) { playing.catch(function () { el('preview-status').textContent = '请点击画面开始取景'; }); }
      el('preview-status').textContent = '正在取景：对准目标，然后点击拍照、拍照读字或拍照翻译。';
    }).catch(function (error) {
      if (generation === cameraGeneration) { el('preview-status').textContent = '无法开启取景（' + error.name + '），请允许浏览器摄像头权限，或使用系统相机入口。'; }
    });
  }
  function frameData(image) {
    var width = image.videoWidth || image.naturalWidth, height = image.videoHeight || image.naturalHeight;
    if (!width || !height) { throw new Error('画面尚未就绪，请稍候再拍'); }
    var ratio = Math.min(1,1920/Math.max(width,height)), canvas = document.createElement('canvas');
    canvas.width = Math.round(width*ratio); canvas.height = Math.round(height*ratio);
    canvas.getContext('2d').drawImage(image,0,0,canvas.width,canvas.height);
    return canvas.toDataURL('image/jpeg',0.9);
  }
  el('preview-start').onclick = startPreview;
  el('preview-stop').onclick = function () { stopPreview(); selectedPhoto = null; el('selected-photo').hidden = true; };
  el('preview-switch').onclick = function () { frontCamera = !frontCamera; startPreview(); };
  el('viewfinder').onclick = function () { this.play(); };
  el('camera-file').onchange = function () {
    var file = this.files[0]; if (!file) { return; }
    if (file.size > 6*1024*1024 || (file.type && file.type !== 'image/jpeg')) { el('preview-status').textContent = '请选择6MB以内的JPEG照片'; this.value = ''; return; }
    stopPreview(); selectedPhoto = null;
    var generation = cameraGeneration, reader = new FileReader();
    reader.onload = function () {
      if (generation !== cameraGeneration) { return; }
      var image = el('selected-photo');
      image.onload = function () { if (generation === cameraGeneration) { selectedPhoto = image; image.hidden = false; el('preview-status').textContent = '照片已确认，请点击拍照保存、拍照读字或拍照翻译。'; } };
      image.onerror = function () { el('preview-status').textContent = '照片无法解码，请重新选择'; };
      image.src = reader.result;
    };
    reader.readAsDataURL(file); this.value = '';
  };
  window.addEventListener('pagehide',stopPreview);
  document.addEventListener('visibilitychange',function () { if (document.hidden) { stopPreview(); } });
  function imageAction(action, source) {
    if (!source && (cameraStream || selectedPhoto)) {
      try {
        var frame = frameData(cameraStream ? el('viewfinder') : selectedPhoto);
        api('/api/camera/upload',{action:action,image:frame.split(',')[1],target_language:el('target-language').value,rotation:parseInt(el('image-rotation').value,10),psm:parseInt(el('ocr-layout').value,10)},actionResult);
        el('preview-status').textContent = '已提交当前画面，处理结果显示在任务列表。';
      } catch (error) { el('preview-status').textContent = error.message; }
      return;
    }
    if (!source) { startPreview(); return; }
    api('/api/camera/action', {action:action,source_image:source || null,camera_id:el('camera-id').value,target_language:el('target-language').value,rotation:parseInt(el('image-rotation').value,10),psm:parseInt(el('ocr-layout').value,10)}, actionResult);
  }
  function checkCapabilities() {
    api('/api/capabilities', null, function (error, result) {
      if (error) { el('capabilities').textContent = error; return; }
      var ocr = result.ocr;
      el('capabilities').textContent = ocr.ready ? 'OCR 语言数据已就绪：' + ocr.installed.join('、') : 'OCR 未就绪：' + (ocr.error || ('缺少 ' + ocr.missing.join('、'))) + '。请运行中文 OCR 数据安装脚本。';
    });
  }
  var names = { queued: '排队中', running: '执行中', succeeded: '已完成', failed: '失败', cancelled: '已取消' };
  function render(tasks) {
    var signature = JSON.stringify(tasks); if (signature === lastTasks) { return; } lastTasks = signature;
    var box = el('tasks'), cameraLoaded = false; box.textContent = '';
    tasks.slice().reverse().forEach(function (task) {
      var card = document.createElement('article'); card.className = 'task';
      addText(card, 'div', names[task.state] || task.state, 'meta');
      var stages = {checking:'检查识别环境',capturing:'正在拍照',ocr:'正在识别文字',translating:'正在翻译'};
      if (task.state === 'running' && stages[task.stage]) { addText(card, 'p', stages[task.stage], 'meta'); }
      addText(card, 'strong', task.text || '语音输入');
      if (task.semantic_queries && task.semantic_queries.length) { addText(card, 'p', '语义扩展：' + task.semantic_queries.join('、'), 'meta'); }
      if (task.semantic_warning) { addText(card, 'p', task.semantic_warning, 'error'); }
      if (task.original) {
        addText(card, 'p', '识别原文：' + task.original);
        if (task.original.length > 4000) { addText(card, 'p', '原文超过4000字，请在下方保留要翻译的段落。', 'hint'); }
        var editor = document.createElement('textarea'); editor.rows = 4; editor.maxLength = 4000;
        editor.setAttribute('aria-label','修改原文后翻译'); editor.value = Object.prototype.hasOwnProperty.call(drafts,task.id) ? drafts[task.id] : task.original;
        editor.oninput = function () { drafts[task.id] = editor.value; }; card.appendChild(editor);
        var translate = addText(card, 'button', '翻译编辑后的原文');
        translate.onclick = function () { api('/api/translate', {text:editor.value,target_language:el('target-language').value}, actionResult); };
      }
      if (task.camera_info && !cameraLoaded) {
        cameraLoaded = true;
        var picker = el('camera-id'), selected = picker.value; picker.textContent = '';
        var automatic = document.createElement('option'); automatic.value = 'auto'; automatic.textContent = '自动选择后置'; picker.appendChild(automatic);
        task.camera_info.forEach(function (camera) { var option = document.createElement('option'); option.value = camera.id; option.textContent = (camera.facing === 'back' ? '后置' : (camera.facing === 'front' ? '前置' : '摄像头')) + ' ' + camera.id; picker.appendChild(option); });
        picker.value = selected; if (!picker.value) { picker.value = 'auto'; }
      }
      if (task.timings) { addText(card, 'div', JSON.stringify(task.timings), 'meta'); }
      if (task.result) { addText(card, 'p', task.result); }
      if (task.error || task.warning) { addText(card, 'p', task.error || task.warning, 'error'); }
      if (task.mode === 'voice_music' || task.mode === 'music_retry' || task.mode === 'voice') {
        var retry = addText(card, 'button', '用完整窗口重新找歌（较慢）');
        retry.onclick = function () { api('/api/music/retry', {source:task.id}, actionResult); };
      }
      if (task.music_candidates) {
        addText(card, 'p', '命中 ' + task.music_total + ' 首；当前候选（最多10首） ' + task.music_candidates.length + ' 首');
        var all = addText(card, 'button', '播放列表全部（最多10首）');
        all.onclick = function () { selectMusic(task.id, 'all'); };
        task.music_candidates.forEach(function (item, index) {
          var row = document.createElement('div'); row.className = 'track';
          addText(row, 'span', (index + 1) + '. ' + item.title + ' · ' + (item.artist || '未知歌手') + ' · ' + (item.album || '') + (item.match === 'fuzzy' ? '（近似）' : (item.match === 'semantic' ? '（语义候选）' : '')));
          var play = addText(row, 'button', '播放'); play.onclick = function () { selectMusic(task.id, String(index + 1)); };
          var alias = addText(row, 'button', '别名'); alias.onclick = function () {
            var value = window.prompt('输入检索别名，多个用 | 分隔。可保存常见识别错字。', item.aliases || '');
            if (value !== null) { api('/api/music/alias', {source:task.id,track_id:item.id,aliases:value}, actionResult); }
          };
          card.appendChild(row);
        });
      }
      if (task.image) { var image = document.createElement('img'); image.src = task.image; image.alt = '本次拍摄结果'; card.appendChild(image);
        var readImage = addText(card, 'button', '读这张照片'); readImage.onclick = function () { imageAction('ocr',task.id); };
        var translateImage = addText(card, 'button', '翻译这张照片'); translateImage.onclick = function () { imageAction('translate',task.id); }; }
      if (task.state === 'running' || task.state === 'queued') {
        var cancel = addText(card, 'button', '取消'); cancel.onclick = function () {
          api('/api/cancel', { task_id: task.id }, function (error) { if (error) { el('message').textContent = error; } poll(); });
        };
      } box.appendChild(card);
    });
  }
  function poll() {
    if (busyPoll) { return; } busyPoll = true;
    api('/api/status', null, function (error, state) {
      busyPoll = false; el('connection').textContent = error ? '后台未连接' : '本机后台在线';
      if (error) { el('message').textContent = error; return; }
      el('session').textContent = state.current_task ? '正在处理任务' : (state.session_active ? '会话中' : '待命');
      var wake = state.wake || {};
      var wakeNames = {disabled:'已停止',preparing_wake:'准备监听唤醒词',recording_wake:'录制唤醒语音',recognizing_wake:'识别唤醒词，暂未收音',preparing_command:'准备接收指令',recording_command:'录制对话指令',recognizing_command:'识别指令，暂未收音',busy:'正在处理任务',music_paused_listener:'音乐播放中，暂停监听',awakened:'已唤醒',error:'监听异常'};
      el('wake-state').textContent = (wake.enabled ? '监听已开启 · ' : '监听已关闭 · ') + (wakeNames[wake.phase] || '等待启动') + (wake.error ? ' · ' + wake.error : '') + (wake.last_cycle_s ? ' · 上轮耗时 ' + wake.last_cycle_s + ' 秒' : '');
      el('record').disabled = !!state.current_task; el('record-music').disabled = !!state.current_task; render(state.tasks);
    });
  }
  function music() {
    api('/api/music/info', null, function (error, info) { el('catalog-info').textContent = error || ('索引 ' + info.count + ' 首 · ' + info.root + ' · ' + (info.normalization === 'opencc' ? '完整简繁体转换' : '有限简繁兼容，请安装 OpenCC 后更新媒体库')); });
    api('/api/music/queue', null, function (error, state) {
      el('playing').textContent = error || (state.path ? (state.paused ? '已暂停 · ' : '正在播放 · ') + state.path.split('/').pop() : '当前没有播放');
    });
  }
  el('check-capabilities').onclick = checkCapabilities;
  Array.prototype.forEach.call(document.querySelectorAll('[data-image-action]'), function (button) { button.onclick = function () { imageAction(button.getAttribute('data-image-action')); }; });
  el('command-form').onsubmit = function (event) { event.preventDefault(); command(el('command').value); };
  el('wake-start').onclick = function () { api('/api/wake', {enabled:true}, actionResult); };
  el('wake-stop').onclick = function () { api('/api/wake', {enabled:false}, actionResult); };
  el('record').onclick = function () { command('', 'voice'); };
  el('record-music').onclick = function () { command('', 'voice_music'); };
  el('scan-music').onclick = function () { api('/api/music/scan', {}, actionResult); };
  Array.prototype.forEach.call(document.querySelectorAll('[data-command]'), function (button) {
    button.onclick = function () { command(button.getAttribute('data-command')); };
  });
  el('search-form').onsubmit = function (event) {
    event.preventDefault();
    var filters = {};
    ['artist','album','genre','year','format'].forEach(function (name) { if (el(name).value.trim()) { filters[name] = el(name).value.trim(); } });
    api('/api/music/search', {query:el('query').value,filters:filters}, actionResult);
  };
  el('refresh-music').onclick = music;
  el('shutdown').onclick = function () {
    if (window.confirm('停止手机后台？再次启动请使用 App 或手机启动入口。')) {
      api('/api/shutdown', {}, function (error) { el('message').textContent = error || '后台正在停止'; });
    }
  };
  api('/api/bootstrap', null, function (error, data) { if (error) { el('message').textContent = error; return; } token = data.token; poll(); music(); checkCapabilities(); });
  window.setInterval(poll, 2500);
}());
