"""Isolated, cancellable model HTTP request with useful server error details."""
import json
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def request_json(url,payload,timeout=180):
    if not 1<=timeout<=3600:raise ValueError("模型请求超时须在1到3600秒之间")
    request=Request(url,data=payload,headers={'Content-Type':'application/json'})
    try:
        with urlopen(request,timeout=timeout) as response:
            body=response.read(4*1024*1024+1)
    except HTTPError as error:
        try:detail=error.read(65536).decode('utf-8','replace')
        finally:error.close()
        try:
            parsed=json.loads(detail);detail=parsed.get('error',parsed.get('message',detail))
            if isinstance(detail,dict):detail=detail.get('message') or json.dumps(detail,ensure_ascii=False)
        except (ValueError,AttributeError):pass
        raise ValueError('模型接口 HTTP '+str(error.code)+'：'+str(detail)[:1500]) from None
    except TimeoutError:
        raise ValueError('模型推理等待超过'+str(timeout)+'秒，请检查输入大小及视觉日志') from None
    except URLError as error:
        raise ValueError('无法连接模型接口：'+str(error.reason)) from None
    if len(body)>4*1024*1024:raise ValueError('模型响应过大')
    return json.loads(body)


def main():
    try:
        result=request_json(sys.argv[1],Path(sys.argv[2]).read_bytes(),int(sys.argv[3]) if len(sys.argv)>3 else 180)
        sys.stdout.write(json.dumps(result,ensure_ascii=False))
    except Exception as error:
        print('模型请求失败：'+str(error),file=sys.stderr);raise SystemExit(1)

if __name__=='__main__':main()
