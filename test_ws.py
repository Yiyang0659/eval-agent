import asyncio, websockets, json

WS_URL = 'ws://saos-leads-ai-data-test.inner.chj.cloud/ws/relay/10375/10375?amp-token=amp_sign_0_1d476b0e-ff5d-488d-a9fb-1998a39b0168'

async def test():
    print('正在连接...')
    try:
        async with websockets.connect(WS_URL, open_timeout=10) as ws:
            print('连接成功！发送 hello...')
            await ws.send(json.dumps({'type':'req','id':'test-1','method':'chat.send','params':{'message':'你好'}}))
            for _ in range(5):
                try:
                    msg = await asyncio.wait_for(ws.recv(), timeout=5)
                    print('收到:', msg[:100])
                except asyncio.TimeoutError:
                    print('等待超时，没有更多消息')
                    break
    except Exception as e:
        print('连接失败:', type(e).__name__, str(e))

asyncio.run(test())
