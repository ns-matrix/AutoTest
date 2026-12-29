"""Lightweight real completion probe without prompt/output logging or stored credentials."""
import time
from urllib.parse import urlsplit
import httpx
from workflow import check_url

async def probe(cfg, transport=None):
    if not cfg.base_url:
        return {'state':'disabled','label':'Disabled'}
    try:
        dest=urlsplit(cfg.base_url)
        if dest.scheme not in ('http','https') or not dest.hostname or dest.username or dest.password or dest.query or dest.fragment:
            return {'state':'error','label':'Invalid endpoint'}
        check_url(cfg.base_url)
    except Exception:
        return {'state':'error','label':'Endpoint blocked or invalid'}
    tick=time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=15,trust_env=False,transport=transport) as client:
            response=await client.post(cfg.base_url.rstrip('/')+'/chat/completions',
                headers={'Authorization':'Bearer '+cfg.api_key} if cfg.api_key else {},
                json={'model':cfg.model,'messages':[{'role':'user','content':'Reply OK.'}],
                      'max_tokens':32,'temperature':0,'stream':False})
        elapsed=round((time.monotonic()-tick)*1000)
        if response.status_code>=400:
            code=response.status_code
            label={401:'Authentication required',403:'Access denied',404:'Endpoint/model not found',429:'Rate limited'}.get(code,'HTTP '+str(code))
            return {'state':'error','label':label,'ms':elapsed}
        message=response.json()['choices'][0]['message']
        if not isinstance(message,dict):
            raise ValueError('Invalid completion')
        content=message.get('content')
        if not isinstance(content,str) or not content.strip():
            return {'state':'degraded','label':'Responded · no text','ms':elapsed}
        return {'state':'connected','label':'Connected','ms':elapsed}
    except httpx.TimeoutException:
        return {'state':'offline','label':'Timed out'}
    except httpx.RequestError:
        return {'state':'offline','label':'Unreachable'}
    except (ValueError,KeyError,IndexError,TypeError):
        return {'state':'error','label':'Invalid model response'}
