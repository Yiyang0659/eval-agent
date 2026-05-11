import asyncio, websockets, json

WS_URL = 'ws://saos-leads-ai-data-test.inner.chj.cloud/ws/relay/10375/10375?amp-token=amp_sign_0_1d476b0e-ff5d-488d-a9fb-1998a39b0168'

async def test():
    async with websockets.connect(WS_URL, open_timeout=10) as ws:
        await ws.send(json.dumps({'type':'req','id':'test-1','method':'chat.send','params':{'message':'你好'}}))
        for _ in range(10):
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=10)
                parsed = json.loads(msg)
                print('=== 消息 ===')
                print(json.dumps(parsed, ensure_ascii=False, indent=2))
            except asyncio.TimeoutError:
                print('--- 超时，没有更多消息 ---')
                break

asyncio.run(test())
