"""Image/OCR validation shared by diagnostics and tasks; no camera access on import."""
import re
import shutil
from pathlib import Path


OCR_LANGUAGES={'zh':'chi_sim','en':'eng','ja':'jpn','ru':'rus','de':'deu','fr':'fra','es':'spa','tr':'tur','ko':'kor',
               'el':'ell','he':'heb','pl':'pol','cs':'ces','pt':'por','fa':'fas','it':'ita','ar':'ara','la':'lat'}


def source_ocr_config(config,source='auto'):
    if source=='auto':return config
    if source not in OCR_LANGUAGES:raise ValueError('原文语言无效')
    languages=OCR_LANGUAGES[source]
    if languages!='eng':languages+='+eng'
    return dict(config,ocr_languages=languages)


def ocr_args(config):
    directory=config.get('tessdata_dir')
    local=Path(config['data_dir']).parent/'ocr-data'
    if not directory and (local/'chi_sim.traineddata').exists():directory=str(local)
    return ['--tessdata-dir',str(Path(directory).expanduser())] if directory else []


def ocr_info(config, runner, cancel=None):
    if not shutil.which('tesseract'):
        return {'ready':False,'installed':[],'missing':config.get('ocr_languages','chi_sim+eng').split('+'),'error':'缺少 tesseract'}
    try:
        result=runner(['tesseract']+ocr_args(config)+['--list-langs'],timeout=10,cancel=cancel)
        installed=[line.strip() for line in result.splitlines() if re.fullmatch(r'[A-Za-z0-9_]+',line.strip())]
        requested=config.get('ocr_languages','chi_sim+eng').split('+')
        missing=[lang for lang in requested if lang not in installed]
        return {'ready':not missing,'installed':installed,'missing':missing,'tessdata_args':ocr_args(config)}
    except Exception as error:
        if cancel is not None and cancel.is_set():raise
        return {'ready':False,'installed':[],'missing':[],'error':str(error)}


def camera_list(runner,cancel=None):
    import json
    cameras=json.loads(runner(['termux-camera-info'],timeout=20,cancel=cancel))
    if not isinstance(cameras,list) or not cameras:
        raise ValueError('未获取到摄像头，请检查 Termux:API 相机权限和设备可用状态')
    return [{'id':str(camera['id']),'facing':str(camera.get('facing','unknown'))} for camera in cameras if isinstance(camera,dict) and 'id' in camera]


def choose_camera(cameras,requested=None):
    if not cameras:raise ValueError('没有可用摄像头')
    if requested not in (None,'','auto'):
        for camera in cameras:
            if camera['id']==str(requested):return camera['id']
        raise ValueError('指定摄像头不可用，请重新检查摄像头列表')
    return next((camera['id'] for camera in cameras if camera['facing']=='back'),cameras[0]['id'])


def capabilities(config, runner):
    return {'camera_command':bool(shutil.which('termux-camera-photo')),
            'camera_info_command':bool(shutil.which('termux-camera-info')),
            'backend':config['backend'],'ocr':ocr_info(config,runner),
            'note':'命令和语言包检查不能代替 Android 权限与真实拍摄验收'}
