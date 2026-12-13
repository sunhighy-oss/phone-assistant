#!/usr/bin/env python3
"""Offline comparison on fixed WAVs; transcripts are not ground truth without references."""
import argparse
import datetime
import json
import re
import subprocess
import time
import unicodedata
from pathlib import Path


def normalized(text):
    return ''.join(c for c in unicodedata.normalize('NFKC', text) if c.isalnum())


def distance(a, b):
    row = list(range(len(b)+1))
    for i, x in enumerate(a, 1):
        new = [i]
        for j, y in enumerate(b, 1):
            new.append(min(new[-1]+1, row[j]+1, row[j-1]+(x != y)))
        row = new
    return row[-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('--audio-dir', required=True)
    parser.add_argument('--contexts', nargs='+', type=int, choices=[0,512,768,1024,1500], default=[512,768])
    parser.add_argument('--limit', type=int, default=5)
    parser.add_argument('--references', help='JSON: recording task ID -> manually verified text')
    parser.add_argument('--output', default='asr-comparison.json')
    args = parser.parse_args()
    config = json.loads(Path(args.config).expanduser().read_text())
    references = json.loads(Path(args.references).read_text()) if args.references else {}
    files = sorted(Path(args.audio_dir).expanduser().glob('*/input.wav'), key=lambda p:p.stat().st_mtime, reverse=True)[:args.limit]
    if not files:
        raise SystemExit('没有找到 input.wav')
    report = {'created': datetime.datetime.now().isoformat(), 'model':config['whisper_model'],
              'note':'无人工参考文本时只比较输出，不判定正确率；简繁体差异未自动折叠。', 'runs':[]}
    target = Path(args.output).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    for wav in files:
        for context in args.contexts:
            # Prevent using a short fixed window on longer audio in this test tool.
            import wave, math
            with wave.open(str(wav),'rb') as audio:
                duration = audio.getnframes()/audio.getframerate()
            if context and math.ceil(duration*50)+64 > context:
                print('跳过超出测试窗口的录音：',wav.parent.name,context,flush=True)
                continue
            prefix = target.parent / ('asr-' + wav.parent.name + '-' + str(context))
            cmd = [config['whisper_bin'],'-m',config['whisper_model'],'-f',str(wav),
                   '-l','zh','-t',str(config.get('asr_threads',config.get('threads',4))),
                   '-bs','5','-bo','5','-ac',str(context),'-otxt','-of',str(prefix)]
            started = time.monotonic()
            entry = {'task':wav.parent.name,'context':context,'audio_s':duration}
            text_file = Path(str(prefix)+'.txt')
            text_file.unlink(missing_ok=True)
            try:
                proc = subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=300)
                log = proc.stdout.decode('utf-8','replace')+proc.stderr.decode('utf-8','replace')
                Path(str(prefix)+'.log').write_text(log)
                entry['code']=proc.returncode
                entry['text']=text_file.read_text().strip() if proc.returncode==0 and text_file.exists() else ''
                entry['timings_ms']={key:float(value) for key,value in re.findall(r'(load|encode|batchd|total) time\s*=\s*([0-9.]+) ms',log)}
                reference = references.get(wav.parent.name)
                if reference is not None and normalized(reference):
                    entry['reference']=reference
                    entry['cer']=distance(normalized(reference),normalized(entry['text']))/len(normalized(reference))
            except subprocess.TimeoutExpired:
                entry['error']='timeout'
            entry['wall_s']=round(time.monotonic()-started,3)
            report['runs'].append(entry)
            target.write_text(json.dumps(report,ensure_ascii=False,indent=2))
            print(json.dumps(entry,ensure_ascii=False),flush=True)
    print('结果：',target)


if __name__=='__main__':
    main()
