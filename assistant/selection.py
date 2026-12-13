"""Conservative recognition of a list selection; never merge punctuation into a number."""
import re
from .media import fold


def choice(text):
    text=fold(text).strip().strip('。！？?! ')
    if text in ('全部','播放全部','全部播放','都播放'):
        return 'all', []
    cleaned=re.sub(r'(播放|选择|选|第|首|个|项|号|号码|请|我要|我选|嗯|啊|呃|吧|谢谢)', '', text)
    pieces=[p for p in re.split(r'[，,、。；;\s]+',cleaned) if p]
    digits=dict(zip('一二两三四五六七八九','1223456789'))
    found=[]
    for piece in pieces:
        if piece.isdigit(): value=int(piece)
        elif piece in digits: value=int(digits[piece])
        elif re.fullmatch(r'[一二三四五六七八九]?十[一二三四五六七八九]?',piece):
            a,b=piece.split('十');value=int(digits.get(a,'1'))*10+int(digits.get(b,'0'))
        elif len(piece)>1 and len(set(piece))==1 and piece[0] in digits:
            value=int(digits[piece[0]])
        elif re.fullmatch(r'[一二两三四五六七八九十]+',piece):
            # Malformed output such as 九十十 is ambiguous, not ninety.
            return 'ambiguous', []
        else:
            return None, []
        found.append(value)
    unique=list(dict.fromkeys(found))
    if len(unique)==1:return str(unique[0]),unique
    if len(unique)>1:return 'ambiguous',unique
    return None,[]


def trim_audio(source, destination):
    """Trim long silence around a short list choice; preserve the original recording."""
    import array, math, sys, wave
    with wave.open(str(source),'rb') as reader:
        params=reader.getparams()
        if params.nchannels!=1 or params.sampwidth!=2:return None
        raw=reader.readframes(reader.getnframes())
    samples=array.array('h');samples.frombytes(raw)
    if sys.byteorder!='little':samples.byteswap()
    width=max(1,int(params.framerate*.02))
    levels=[math.sqrt(sum(x*x for x in samples[i:i+width])/max(1,len(samples[i:i+width]))) for i in range(0,len(samples),width)]
    if not levels:return None
    noise=sorted(levels)[len(levels)//5]
    threshold=max(120,noise*3)
    active=[i for i,rms in enumerate(levels) if rms>=threshold]
    if len(active)<3:return None
    start=max(0,active[0]*width-int(.3*params.framerate))
    end=min(len(samples),(active[-1]+1)*width+int(.5*params.framerate))
    with wave.open(str(destination),'wb') as writer:
        writer.setnchannels(1);writer.setsampwidth(2);writer.setframerate(params.framerate)
        writer.writeframes(raw[start*2:end*2])
    return {'original_s':len(samples)/params.framerate,'trimmed_s':(end-start)/params.framerate,'threshold':threshold}
