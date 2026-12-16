from __future__ import annotations
import asyncio, json, time
from pathlib import Path
import httpx

BASE="https://api.toobit.com"
FRAMES={"5m":300000,"15m":900000,"1h":3600000,"4h":14400000}

def rows(x):
    if isinstance(x,list): return x
    if isinstance(x,dict):
        for k in ("data","contracts"):
            if isinstance(x.get(k),list): return x[k]
    return []

def ema(v,n):
    a=2/(n+1); z=sum(v[:n])/n
    for x in v[n:]: z=a*x+(1-a)*z
    return z

def rsi(v,n=14):
    d=[v[i]-v[i-1] for i in range(1,len(v))]
    g=sum(max(x,0) for x in d[:n])/n
    l=sum(max(-x,0) for x in d[:n])/n
    for x in d[n:]:
        g=((n-1)*g+max(x,0))/n; l=((n-1)*l+max(-x,0))/n
    return 100 if l==0 else 100-100/(1+g/l)

NON_CRYPTO_CATEGORIES={"stocks","equities","commodities","forex" ,"indices"}

def is_crypto_contract(contract, listed_coins):
    """Accept only active USDT perpetuals whose underlying is a listed Toobit coin."""
    symbol=str(contract.get("symbol","")).upper()
    underlying=str(contract.get("underlying","")).strip().upper()
    categories=contract.get("categories") or []
    category_names={str(x).strip().lower() for x in categories}
    if contract.get("status")!="TRADING" or not symbol.endswith("-SWAP-USDT"):
        return False
    if not underlying or contract.get("quoteAsset")!="USDT":
        return False
    if underlying not in listed_coins or category_names & NON_CRYPTO_CATEGORIES:
        return False
    return True

def is_fresh_candle(candle_open_time, now_ms, interval_ms, tolerance_ms=120_000):
    # The scanner removes the currently forming candle, so the latest retained
    # candle can be almost two intervals old by its opening timestamp.
    age = now_ms - int(candle_open_time)
    return 0 <= age <= (2 * interval_ms) + tolerance_ms

def analyze(symbol,frame,bars):
    if len(bars)<60: return None
    c=[float(x[4]) for x in bars]
    if any(x<=0 for x in c): return None
    fast,slow=ema(c,20),ema(c,50); mom=rsi(c)
    tr=[max(float(b[2])-float(b[3]),abs(float(b[2])-float(a[4])),abs(float(b[3])-float(a[4]))) for a,b in zip(bars[:-1],bars[1:])]
    atr=sum(tr[-14:])/14
    if atr<=0: return None
    lp=2*(fast>slow)+(c[-1]>fast)+(50<=mom<=68)
    sp=2*(fast<slow)+(c[-1]<fast)+(32<=mom<=50)
    side="LONG" if lp>=sp else "SHORT"; points=max(lp,sp)
    if points<3 or (side=="LONG" and mom>=72) or (side=="SHORT" and mom<=28): return None
    entry=c[-1]; dist=1.5*atr
    stop=entry-dist if side=="LONG" else entry+dist
    t1=entry+2*dist if side=="LONG" else entry-2*dist
    t2=entry+3*dist if side=="LONG" else entry-3*dist
    risk=dist/entry*100
    return {"symbol":symbol,"direction":side,"timeframe":frame,"entry":round(entry,10),"stop_loss":round(stop,10),"take_profit_1":round(t1,10),"take_profit_2":round(t2,10),"risk_reward_target_1":2.0,"risk_percent":round(risk,3),"risk_level":"LOW" if risk<1 else "MEDIUM" if risk<2.5 else "HIGH","quality_score":min(100,round(points/4*100)),"probability":None,"probability_status":"NOT_CALIBRATED","indicators":{"ema20":round(fast,10),"ema50":round(slow,10),"rsi14":round(mom,2),"atr14":round(atr,10)},"candle_open_time":int(bars[-1][0])}

async def fetch(client,path,params=None):
    r=await client.get(BASE+path,params=params); r.raise_for_status(); return r.json()

async def scan_frame(client,frame):
    info=await fetch(client,"/api/v1/exchangeInfo")
    contracts=info.get("contracts",[]) if isinstance(info,dict) else []
    listed_coins = {str(x.get("coinId", "")).upper() for x in (info.get("coins", []) if isinstance(info, dict) else []) if isinstance(x, dict) and x.get("coinId")}
    if not listed_coins:
        raise RuntimeError("Toobit coin registry missing; refusing to publish an unverified universe.")
    symbols = [x["symbol"] for x in contracts if is_crypto_contract(x, listed_coins)]
    try:
        ticks=rows(await fetch(client,"/quote/v1/contract/ticker/24hr"))
        volume={x.get("s"):float(x.get("qv",0) or 0) for x in ticks if x.get("s")}
    except Exception: volume={}
    symbols.sort(key=lambda s:volume.get(s,0),reverse=True)
    selected=symbols[:50] if volume else symbols[:30]
    sem=asyncio.Semaphore(5)
    async def one(symbol):
        async with sem:
            try:
                now=int(time.time()*1000); step=FRAMES[frame]
                data=rows(await fetch(client,"/quote/v1/klines",{"symbol":symbol,"interval":frame,"startTime":now-step*999,"endTime":now,"limit":1000}))
                if len(data)<61:return None
                data=data[:-1]
                if not is_fresh_candle(data[-1][0], now, step):return None
                sig=analyze(symbol,frame,data)
                if not sig or sig["quality_score"]<75:return None
                sig["quote_volume_24h"]=round(volume.get(symbol,0),2)
                sig["data_age_seconds"]=max(0,(now-int(data[-1][0]))//1000)
                return sig
            except Exception:return None
    found=[x for x in await asyncio.gather(*(one(s) for s in selected)) if x]
    return found,{"ok":True,"scanned_symbols":len(selected),"signals_count":len(found)}

async def main():
    async with httpx.AsyncClient(timeout=20) as client:
        results=await asyncio.gather(*(scan_frame(client,f) for f in FRAMES),return_exceptions=True)
    signals=[]; status={}; errors=[]
    for frame,result in zip(FRAMES,results):
        if isinstance(result,BaseException):
            status[frame]={"ok":False,"error":str(result)}; errors.append(frame+": "+str(result))
        else:
            found,meta=result; signals.extend(found); status[frame]=meta
    signals.sort(key=lambda x:(x["quality_score"],-x["risk_percent"],x["quote_volume_24h"]),reverse=True)
    if not any(x.get("ok") for x in status.values()): raise RuntimeError("All timeframe scans failed; refusing to publish.")
    snapshot={"service":"NOVA read-only Toobit futures scanner","generated_at":int(time.time()*1000),"intervals":list(FRAMES),"minimum_quality":75,"signals_count":len(signals),"signals":signals,"interval_status":status,"errors":errors,"probability_note":"quality_score is not a calibrated win probability; probability is not available yet.","account_access":False,"trading_enabled":False}
    Path("signals.json").write_text(json.dumps(snapshot,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("Published snapshot:",len(signals),"signals")

if __name__=="__main__": asyncio.run(main())
