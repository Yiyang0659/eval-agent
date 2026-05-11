import asyncio, websockets, json, time

WS_URL = 'ws://saos-leads-ai-data-test.inner.chj.cloud/ws/relay/10375/10375?amp-token=amp_sign_0_1d476b0e-ff5d-488d-a9fb-1998a39b0168'

async def test():
    print('第1步：建立连接...')
    ws = await websockets.connect(WS_URL, compression=None, open_timeout=15)
    print(f'连接状态: {ws.state}')

    print('第2步：发送 warmup 你好...')
    await ws.send(json.dumps({'type':'req','id':'w1','method':'chat.send','params':{'message':'你好'}}))

    got_final = False
    while True:
        try:
            raw = await asyncio.wait_for(ws.recv(), timeout=15)
            msg = json.loads(raw)
            event = msg.get('event')
            payload = msg.get('payload', {})
            if event == 'chat' and payload.get('state') == 'final':
                print('warmup 收到 final，连接状态:', ws.state)
                got_final = True
                break
        except asyncio.TimeoutError:
            print('warmup 超时')
            break

    print(f'warmup 完成，got_final={got_final}，连接状态: {ws.state}')

    print('第3步：等待 25 秒（模拟 grace period）...')
    await asyncio.sleep(25)
    print(f'等待后连接状态: {ws.state}')

    print('第4步：发送真实测试问题...')
    try:
        await ws.send(json.dumps({'type':'req','id':'q1','method':'chat.send','params':{'message':'理想L6的价格是多少'}}))
        print('发送成功，等待回复...')
        for _ in range(8):
            raw = await asyncio.wait_for(ws.recv(), timeout=15)
            msg = json.loads(raw)
            event = msg.get('event')
            state = msg.get('payload',{}).get('state','')
            print(f'收到: event={event} state={state}')
            if event == 'chat' and state == 'final':
                print('收到 final！测试成功')
                break
    except Exception as e:
        print(f'第4步失败: {type(e).__name__}: {e}')

    await ws.close()

asyncio.run(test())
