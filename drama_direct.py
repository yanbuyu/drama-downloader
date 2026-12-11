#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""红果短剧直连上游的 Python 客户端 (GPL-3.0)，无需什锦铺 App/Rust/Frida。
移植自 https://github.com/ch6vip/novel-sound 的注册、搜索、目录、详情和 V5 取流。
按原协议处理上游的内容响应；错误回包保留真实失败状态。
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import sys
import random
import secrets
import string
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, urlencode, urlsplit, urlunsplit

import requests
from drama_sign import aes_cbc_enc, aes_cbc_dec, pad16, sign_headers
from drama_v5 import sign_v5

TT_FIXED=base64.b64decode('TdTC5rgxYgkOUrPHpnM7pByyRiuCmrWKGWs521cXdST0m69/COjWjSanLjfBqVovHwWlGJKu8pSXMrYqOKrdWA==')
SPADE_CONSTANTS=bytes([77,212,194,230,184,49,98,9,14,82,179,199,166,115,59,164,28,178,70,43,130,154,181,138,25,107,57,219,87,23,117,36,244,155,175,127,8,232,214,141,38,167,46,55,193,169,90,47,31,5,165,24,146,174,242,148,151,50,182,42,56,170,221,88])
DEFAULT_UA='com.dragon.read/66732 (Linux; U; Android 10; zh_CN; Pixel 4 XL; Build/QD1A.190821.007;tt-ok/3.12.13.4-tiktok)'
DRAGON_UA='com.dragon.read/65132 (Linux; U; Android 10; zh_CN; MI 12; Build/MMB29M; Cronet/TTNetVersion:9ac8d95c 2024-11-25 QuicVersion:3f326df4 2024-11-14)'
VERSION='65132'
VIDEO_DETAIL_UA='com.phoenix.read/73932 (Linux; U; Android 14; zh_CN; 23127PN0CC; Build/UKQ1.230804.001; Cronet/TTNetVersion:8d40f833 2026-03-03 QuicVersion:21ac1950 2025-11-18)'
VIDEO_DETAIL_URL=('https://api5-normal-sinfonlineb.fqnovel.com/novel/player/video_detail/v1/?iid={install_id}'
    '&device_id={device_id}&ac=wifi&channel=xiaomi_8662_64&aid=8662&app_name=novelread&version_code=73932'
    '&version_name=7.3.9.32&device_platform=android&os=android&ssmix=a&device_type=23127PN0CC'
    '&device_brand=Xiaomi&language=zh&os_api=34&os_version=14&manifest_version_code=73932'
    '&resolution=1200*2670&dpi=460&update_version_code=73932&host_abi=arm64-v8a&dragon_device_type=phone'
    '&pv_player=73932&compliance_status=0&need_personal_recommend=1&player_so_load=1&is_android_pad_screen=0')
# Exact detail identity/body copied from ch6vip/novel-sound rust/src/endpoints/base.rs
# Used only when the current working client detail configuration has no episodes.
UPSTREAM_DETAIL_URL=(
    'https://api5-normal-sinfonlineb.fqnovel.com/novel/player/video_detail/v1/?iid={install_id}'
    '&device_id={device_id}&ac=wifi&channel=update_64&aid=8662&app_name=novelread'
    '&version_code=71332&version_name=7.1.3.32&device_platform=android&os=android&ssmix=a'
    '&device_type=25053RT47C&device_brand=Redmi&language=zh&os_api=36&os_version=16'
    '&manifest_version_code=71332&resolution=1280*2772&dpi=520&update_version_code=71332'
    '&host_abi=arm64-v8a&dragon_device_type=phone&pv_player=71332&compliance_status=0'
    '&need_personal_recommend=1&player_so_load=1&is_android_pad_screen=0')
UPSTREAM_DETAIL_UA=(
    'com.phoenix.read/71332 (Linux; U; Android 16; zh_CN; 25053RT47C;'
    ' Build/BP2A.250605.031.A3; Cronet/TTNetVersion:04657795 2026-01-23'
    ' QuicVersion:c67e9834 2025-09-08)')
DIRECTORY_SUFFIX=('&book_info_md5=&need_version=true&device_id={device_id}&ac=wifi&channel=xiaomi_1967_64'
    '&aid=1967&app_name=novelapp&version_code=65132&version_name=6.5.1.32&device_platform=android'
    '&os=android&ssmix=a&device_type=FRD-AL10&device_brand=honor&language=zh&os_api=28'
    '&os_version=9&manifest_version_code=65132&resolution=1080*1920&dpi=480&update_version_code=65132'
    '&pv_player=65132&=&need_personal_recommend=1&player_so_load=1&is_android_pad_screen=0'
    '&host_abi=arm64-v8a&dragon_device_type=phone&rom_version=FRD-AL10+8.0.0.556%28C00%29&compliance_status=0')
SEARCH_SUFFIX=('&tab_name=store&pad_column_cover=0&is_first_enter_search=false&iid={install_id}'
    '&device_id={device_id}&ac=wifi&channel=xiaomi_1967_64&aid=1967&app_name=novelapp'
    '&version_code=65132&version_name=6.5.1.32&device_platform=android&os=android&ssmix=a'
    '&device_type=FRD-AL10&device_brand=honor&language=zh&os_api=28&os_version=9'
    '&manifest_version_code=65132&resolution=1080%2A1920&dpi=480&update_version_code=65132'
    '&pv_player=65132&gender=2&need_personal_recommend=1&player_so_load=1&is_android_pad_screen=0'
    '&host_abi=arm64-v8a&dragon_device_type=phone&rom_version=FRD-AL10%2B8.0.0.556%28C00%29&compliance_status=0')


class DirectError(RuntimeError):
    pass


def _diagnostic_json(response, stage):
    """只报告关键 HTTP 响应特征；不输出冗长的 JSON 异常堆栈。"""
    try:
        return response.json()
    except ValueError:
        body = response.content
        content_type = response.headers.get('Content-Type', 'unknown')
        prefix = body.lstrip()[:32].lower()
        if not body.strip():
            kind = '空响应'
        elif 'html' in content_type.lower() or prefix.startswith((b'<html', b'<!doctype')):
            kind = 'HTML网页'
        elif prefix.startswith(b'<?xml'):
            kind = 'XML响应'
        elif body.startswith(b'\x1f\x8b'):
            kind = 'GZIP二进制'
        else:
            kind = '无效JSON或其他响应格式'
        detail = (f'JSON诊断[{stage}]: HTTP={response.status_code}, '
                  f'Content-Type={content_type}, Length={len(body)}, Type={kind}')
        print(f'[drama-direct] {detail}', file=sys.stderr, flush=True)
        raise ValueError(detail) from None


def tt_encrypt(data:bytes, randomness:bytes|None=None)->bytes:
    random32 = randomness if randomness is not None else secrets.token_bytes(32)
    if len(random32)!=32: raise ValueError('tt_random must be 32 bytes')
    h=hashlib.sha512(hashlib.sha512(random32).digest()+TT_FIXED).digest()
    payload=hashlib.sha512(data).digest()+data
    return b'\x74\x63\x05\x10\x00\x00'+random32+aes_cbc_enc(pad16(payload),h[:16],h[16:32])


def json_body(obj:dict)->bytes:
    return json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode()


def random_alnum(n):
    return ''.join(secrets.choice(string.ascii_letters+string.digits) for _ in range(n))


def reg_params(info):
    now=int(time.time()); ms=int(time.time()*1000)
    return dict(tt_data='a',os_api=info['os_api'],device_type=info['device_type'],ssmix='a',
        manifest_version_code=info['version_code'],dpi=info['dpi'],version_name=info['version_name'],
        ts=str(now),cpu_support64='true',app_type='normal',appTheme='light',ac='wifi',host_abi='arm64-v8a',
        update_version_code=info['version_code'],channel='xiaomi_1967_64',_rticket=str(ms),
        device_platform='android',version_code=info['version_code'],cdid=info['cdid'],os='android',
        is_android_pad='0',openudid=info['openudid'],package='com.dragon.read',resolution=info['resolution'],
        os_version=info['os_version'],language='zh',device_brand='Xiaomi',need_personal_recommend='1',
        aid='1967',minor_status='0',app_name='novel',mcc_mnc='46007')


def register_phoenix_device(*, mock_origin=None, timeout=20)->dict:
    """Register a com.phoenix.read guest using the same app identity as video detail.

    Unlike the legacy novel-app registration this uses aid=8662, its own
    version/channel, and the matching Xiaomi 14 profile. Device IDs are still
    obtained from the server, never invented as proof of registration.
    """
    info={'cdid':str(uuid.uuid4()),'openudid':secrets.token_hex(8),
          'clientudid':str(uuid.uuid4()),'oaid':str(uuid.uuid4()),
          'req_id':str(uuid.uuid4())}
    now=int(time.time()*1000)
    oa={'req_id':info['oaid'],'hw_id_version_code':'0','take_ms':'6',
        'is_track_limited':'false','query_times':'1','id':info['oaid'],
        'time':str(now-200)}
    head={
        'display_name':'红果免费短剧','update_version_code':73932,
        'manifest_version_code':73932,'app_version_minor':'7.3.9.32',
        'aid':8662,'channel':'xiaomi_8662_64','package':'com.phoenix.read',
        'app_version':'7.3.9.32','version_code':73932,
        'os':'Android','os_version':'14','os_api':34,
        'device_model':'23127PN0CC','device_brand':'Xiaomi',
        'device_manufacturer':'Xiaomi','cpu_abi':'arm64-v8a',
        'language':'zh','timezone':8,'access':'wifi','region':'CN',
        'tz_name':'Asia/Shanghai','tz_offset':28800,
        'cdid':info['cdid'],'openudid':info['openudid'],
        'clientudid':info['clientudid'],'ipv6_list':[],
        'sim_serial_number':[],'oaid':oa,'oaid_may_support':True,
        'req_id':info['req_id'],'device_platform':'android','guest_mode':0,
        'is_system_app':0,'sdk_flavor':'china','device_id':'0','install_id':'0',
    }
    payload={'magic_tag':'ss_app_log','header':head,'_gen_time':now}
    body=tt_encrypt(gzip.compress(json_body(payload)))
    url=('https://log5-applog-lq.fqnovel.com/service/2/device_register/?'
         +urlencode({'req_id':info['req_id'],'tt_data':'a'}))
    if mock_origin:
        u=urlsplit(url)
        url=mock_origin.rstrip('/')+u.path+'?'+u.query
    ua=('com.phoenix.read/73932 (Linux; U; Android 14; zh_CN; '
        '23127PN0CC; Build/UKQ1.230804.001; '
        'Cronet/TTNetVersion:8d40f833 2026-03-03 '
        'QuicVersion:21ac1950 2025-11-18)')
    headers={'Content-Type':'application/octet-stream;tt-data=a',
             'log-encode-type':'gzip','sdk-version':'2',
             'passport-sdk-version':'5051452',
             'x-vc-bdturing-sdk-version':'4.0.3.cn','x-ss-dp':'8662',
             'X-SS-STUB':hashlib.md5(body).hexdigest().upper(),
             'User-Agent':ua}
    try:
        response=requests.post(url,data=body,headers=headers,timeout=timeout)
        response.raise_for_status()
        result=_diagnostic_json(response, "红果设备注册")
        if not isinstance(result,dict):
            raise ValueError('register response is not an object')
    except (requests.RequestException,ValueError) as exc:
        raise DirectError(f'红果设备注册失败：{exc}') from exc
    device_id=str(result.get('device_id_str') or result.get('device_id') or '')
    install_id=str(result.get('install_id_str') or result.get('install_id') or '')
    if not device_id.strip() or device_id=='0' or not install_id.strip() or install_id=='0':
        raise DirectError('红果设备注册未返回可用的设备ID')
    cookies=getattr(response,'cookies',None)
    def cookie(name):
        if cookies is None:return ''
        try:return str(cookies.get(name) or '')
        except (AttributeError,TypeError):return ''
    return {'device_id':device_id,'install_id':install_id,'cdid':info['cdid'],
            'ttreq':cookie('ttreq'),'store_region':cookie('store-region'),
            'store_region_src':cookie('store-region-src'),
            'openudid':info['openudid'],'app_id':'8662','app_name':'novelread',
            'registered_version_code':'73932','version_name':'7.3.9.32',
            'channel':'xiaomi_8662_64','device_type':'23127PN0CC',
            'os_version':'14','user_agent':ua,'origin':'server_registered',
            'server_verified':False,'status':'active',
            'created_time':time.strftime('%Y-%m-%d %H:%M:%S')}


def register_device(*, mock_origin: str|None=None, timeout=20, app_id='1967')->dict:
    """Register the matching app identity; default keeps legacy source behavior."""
    if str(app_id)=='8662':
        return register_phoenix_device(mock_origin=mock_origin,timeout=timeout)
    dev={'device_type':'MI 12','os_api':'29','os_version':'10','resolution':'1440*2392','dpi':'560',
         'cdid':str(uuid.uuid4()),'uuid':str(uuid.uuid4()),'clientudid':str(uuid.uuid4()),
         'openudid':secrets.token_hex(8),'version_code':VERSION,'version_name':'6.5.1.32'}
    ua=DRAGON_UA
    header={
       'display_name':'番茄小说','update_version_code':VERSION,'manifest_version_code':VERSION,
       'aid':1967,'channel':'xiaomi_1967_64','package':'com.dragon.read','app_version':dev['version_name'],
       'version_code':VERSION,'sdk_version':'v04.04.05-ov-android','sdk_target_version':29,
       'os':'Android','os_version':'10','os_api':'29','device_model':'MI 12','device_brand':'Xiaomi',
       'device_manufacturer':'Google','device_category':'phone','cpu_abi':'arm64-v8a','release_build':str(uuid.uuid4()),
       'density_dpi':'560','display_density':'mdpi','resolution':'1440x2392','language':'zh',
       'mac':':'.join(secrets.token_hex(1).upper() for _ in range(6)), 'timezone':8,
       'access':'wifi','not_request_sender':0,'carrier':'CHINA MOBILE','mcc_mnc':'46007',
       'rom':'EMUI-'+random_alnum(13),'rom_version':random_alnum(2),
       'sig_hash':hashlib.md5(str(uuid.uuid4()).encode()).hexdigest(),'openudid':dev['openudid'],
       'clientudid':dev['clientudid'],'sim_serial_number':[],'region':'CN','tz_name':'Asia/Shanghai',
       'tz_offset':28800,'sim_region':'cn'
    }
    body={'magic_tag':'ss_app_log','header':header,'_gen_time':int(time.time()*1000)}
    encoded=tt_encrypt(gzip.compress(json_body(body)))
    url='https://log.snssdk.com/service/2/device_register/?'+urlencode(sorted(reg_params(dev).items()))
    if mock_origin:
        u=urlsplit(url);url=mock_origin.rstrip('/')+u.path+'?'+u.query
    try:
        response=requests.post(url,data=encoded,headers={'Content-Type':'application/octet-stream;tt-data=a',
              'Accept-Encoding':'gzip','User-Agent':ua},timeout=timeout)
        response.raise_for_status()
        j=_diagnostic_json(response, "设备注册")
    except (requests.RequestException,ValueError) as e:
        raise DirectError(f'设备注册失败: {e}') from e
    device_id=str(j.get('device_id_str') or j.get('device_id') or '')
    install_id=str(j.get('install_id_str') or j.get('install_id') or '')
    if not device_id.strip() or not install_id.strip():
        raise DirectError(f'设备注册未返回有效ID，响应状态：{str(j.get("message") or j.get("error") or j.get("code"))[:200]}')
    return {'device_id':device_id,'install_id':install_id,'cdid':dev['cdid'],
            'openudid':dev['openudid'],'status':'active','app_id':'1967','origin':'server_registered',
            'registered_version_code':VERSION,
            'created_time':time.strftime('%Y-%m-%d %H:%M:%S')}


def generate_local_device(app_id='1967') -> dict:
    """Create a local device identity to try before server registration.

    This is an active *local candidate*, not a claim of server-side
    registration. The first successful upstream request confirms usability;
    authentication rejection triggers real device registration.
    """
    phoenix=str(app_id)=='8662'
    return {
        'device_id': str(secrets.randbelow(9 * 10**17) + 10**17),
        'install_id': str(secrets.randbelow(9 * 10**17) + 10**17),
        'app_id': '8662' if phoenix else '1967',
        'app_name': 'novelread' if phoenix else 'novelapp',
        'registered_version_code': '73932' if phoenix else VERSION,
        'version_name': '7.3.9.32' if phoenix else '6.5.1.32',
        'channel': 'xiaomi_8662_64' if phoenix else 'xiaomi_1967_64',
        'device_type': '23127PN0CC' if phoenix else 'MI 12',
        'os_version': '14' if phoenix else '10',
        'cdid': str(uuid.uuid4()),
        'openudid': secrets.token_hex(8),
        'status': 'active',
        'origin': 'local_generated',
        'server_verified': False,
        'user_agent': VIDEO_DETAIL_UA if phoenix else DRAGON_UA,
        'created_time': time.strftime('%Y-%m-%d %H:%M:%S'),
    }


class DevicePool:
    """可导入什锦铺原始 JSON 池，自动注册并轮询，线程安全落盘。"""
    def __init__(self,path:str,desired=5,mock_origin=None):
        self.path=Path(path)
        self.desired=desired
        self.mock_origin=mock_origin
        self._lock=threading.RLock()
        self._seq=0
        self._devices=[]
        self.path.parent.mkdir(parents=True,exist_ok=True)
        if self.path.exists():
            value=json.loads(self.path.read_text('utf-8'))
            raw=value.get('android',[]) if isinstance(value,dict) else value
            if not isinstance(raw,list): raise DirectError('设备池 JSON 非数组')
            self._devices=[dict(d) for d in raw if isinstance(d,dict)
                  and str(d.get('device_id','')).strip() and str(d.get('install_id','')).strip()
                  and d.get('status','active')=='active']
            for device in self._devices:
                device.setdefault('app_id','8662' if str(device.get('registered_version_code')) in ('73932','71332','74332') else '1967')

    def _save(self):
        output={'android':self._devices,'last_update':time.strftime('%Y-%m-%d %H:%M:%S')}
        temp=self.path.with_name(self.path.name+'.tmp')
        with temp.open('w',encoding='utf-8') as f:
            json.dump(output,f,ensure_ascii=False,indent=2)
        try: os.chmod(temp,0o600)
        except OSError: pass
        os.replace(temp,self.path)

    def ensure(self, count=None, *, app_id='1967'):
        """Fill the app-specific device cache; Phoenix always uses real registrations.

        Existing novel-app (1967) callers keep their legacy local-candidate
        fallback. Playback (8662) never counts generated IDs as registered.
        """
        n=self.desired if count is None else count
        if not 1<=n<=20: raise DirectError('设备池数量需在 1–20')
        app_id=str(app_id)
        if app_id not in ('1967','8662'):
            raise DirectError('未知设备应用类型：'+app_id)
        with self._lock:
            if app_id=='8662':
                active=lambda: [d for d in self._devices
                    if str(d.get('app_id','1967'))=='8662'
                    and d.get('origin')=='server_registered']
                while len(active())<n:
                    # Do not silently fall back to an unregistered random ID.
                    device=register_device(mock_origin=self.mock_origin,app_id='8662')
                    if not str(device.get('device_id','')).strip() or not str(device.get('install_id','')).strip():
                        raise DirectError('红果设备注册未返回有效设备ID')
                    device=dict(device)
                    device['app_id']='8662'
                    device['origin']='server_registered'
                    device.setdefault('status','active')
                    device.setdefault('server_verified',False)
                    if any(d['device_id']==device['device_id'] for d in self._devices):
                        raise DirectError('红果设备注册返回重复设备ID')
                    self._devices.append(device)
                    self._save()
                return len(active())

            # Preserve previous novel-app behavior for existing callers.
            registration_failed=False
            active_1967=lambda: [d for d in self._devices
                 if str(d.get('app_id','1967'))=='1967']
            while len(active_1967())<n:
                if not registration_failed:
                    try:
                        device=register_device(mock_origin=self.mock_origin)
                        device.setdefault('origin','server_registered')
                    except (DirectError, requests.RequestException):
                        registration_failed=True
                if registration_failed or any(x['device_id']==device['device_id'] for x in self._devices):
                    device=generate_local_device()
                while any(x['device_id']==device['device_id'] for x in self._devices):
                    device=generate_local_device()
                device.setdefault('server_verified',False)
                self._devices.append(device)
                self._save()
            return len(self._devices)

    def get(self, app_id='1967'):
        """Prefer cached real Phoenix identities, register once on an empty pool."""
        app_id=str(app_id)
        with self._lock:
            if app_id=='8662':
                same=[d for d in self._devices
                      if str(d.get('app_id','1967'))=='8662'
                      and d.get('origin')=='server_registered']
                if not same:
                    # First use: register --devices count, then persist locally.
                    # An existing registered device (e.g. the Actions prefill)
                    # is reused without registering the remaining default slots.
                    self.ensure(self.desired,app_id='8662')
                    same=[d for d in self._devices
                          if str(d.get('app_id','1967'))=='8662'
                          and d.get('origin')=='server_registered']
            else:
                same=[d for d in self._devices if str(d.get('app_id','1967'))==app_id]
                if not same:
                    device=generate_local_device(app_id=app_id)
                    self._devices.append(device)
                    self._save()
                    same=[device]
            device=same[self._seq%len(same)]
            self._seq+=1
            device['use_count']=int(device.get('use_count',0))+1
            return dict(device)

    def mark_verified(self, device_id):
        with self._lock:
            for device in self._devices:
                if device['device_id']==device_id and not device.get('server_verified'):
                    device['server_verified']=True
                    self._save()
                    break

    def replace_rejected(self, device_id, app_id='1967'):
        """Rotate within the same app; when exhausted, register that exact app."""
        app_id=str(app_id)
        with self._lock:
            self._devices=[d for d in self._devices if d['device_id']!=device_id]
            self._save()
            others=[d for d in self._devices
                    if str(d.get('app_id','1967'))==app_id
                    and (app_id!='8662' or d.get('origin')=='server_registered')]
            if others:
                return dict(others[0])
            try:
                if app_id=='1967':
                    device=register_device(mock_origin=self.mock_origin)
                else:
                    device=register_device(mock_origin=self.mock_origin,app_id='8662')
                device.setdefault('origin','server_registered')
            except (DirectError, requests.RequestException):
                if app_id=='8662':
                    raise
                device=generate_local_device()
            device.setdefault('app_id',app_id)
            device.setdefault('server_verified',False)
            self._devices.append(device)
            self._save()
            return dict(device)

    def status(self):
        with self._lock:
            return [{'device_id':d['device_id'], 'status':d.get('status','active'),
                     'app_id':d.get('app_id','1967'),'origin':d.get('origin','existing'), 
                     'server_verified':bool(d.get('server_verified',False)),
                     'use_count':d.get('use_count',0)} for d in self._devices]

    def retire(self,device_id):
        with self._lock:
            self._devices=[d for d in self._devices if d['device_id']!=device_id]
            self._save()


def b64decode(text):
    return base64.b64decode(text.strip()+'='*((-len(text.strip()))%4))


def decrypt_spade_url(text,seed):
    if text.startswith(('http://','https://')): return text
    try: data=b64decode(text)
    except (ValueError,base64.binascii.Error): return ''
    if data.startswith(b'http'): return data.decode('utf-8','replace')
    if len(data)<5 or data[0]!=0xa8 or data[2]!=1 or data[3]!=0 or not seed:return ''
    ct=data[4:4+((len(data)-4)//16)*16]
    if not ct:return ''
    h=hashlib.sha512(hashlib.sha512(seed).digest()+SPADE_CONSTANTS).digest()
    plain=aes_cbc_dec(ct,h[:16],h[16:32])
    padding=plain[-1]
    if 1<=padding<=16 and plain[-padding:]==bytes([padding])*padding:
        plain=plain[:-padding]
    return plain.rstrip(b'\0').decode('utf-8','replace')


def derive_spade_key(value):
    try: raw=b64decode(value)
    except (ValueError,base64.binascii.Error): return ''
    if len(raw)<3:return ''
    n=len(raw)-(raw[0]^raw[1]^raw[2])+47
    if n<33 or n+1>len(raw):return ''
    src=raw[1:1+n]
    prev_a,prev_b=0x55,0xF6
    buf=bytearray(n)
    for i,cur in enumerate(src):
        if i&1:
            keep=cur
        else:
            keep=prev_a
            prev_a,prev_b=prev_b,cur
        buf[i]=((prev_a^cur)-i.bit_count()-0x15)&255
        prev_a=keep
    try:
        k=bytes.fromhex(bytes(buf[1:33]).decode())
        return k.hex() if len(k)==16 else ''
    except (ValueError,UnicodeDecodeError): return ''


def _int(text):
    try:return int(str(text))
    except (TypeError,ValueError):return 0


def _codec_ok(info):
    meta=info.get('video_meta') if isinstance(info.get('video_meta'),dict) else {}
    codec=' '.join(str(x or '') for x in (info.get('codec_type'),meta.get('codec_type'),info.get('gear_des_key'))).lower()
    return 'bytevc2' not in codec


def _metric(info,key):
    meta=info.get('video_meta') if isinstance(info.get('video_meta'),dict) else {}
    return _int(meta.get(key) or info.get(key))


def parse_v5_sources(payload,vid, *, include_bytevc2=False, fetch_fallback=None):
    """解析 V5 视频模型所有可播放档位，保留来源质量和内容密钥。"""
    data=payload.get('data',{})
    if not isinstance(data,dict):raise DirectError('V5响应没有data对象')
    candidates=[]
    for group in (data.get('1004'), data):
        if isinstance(group,dict):
            entry=group.get(vid)
            if isinstance(entry,dict):candidates.append(entry)
    if not candidates:
        for group in data.values():
            if isinstance(group,dict) and isinstance(group.get(vid),dict):
                candidates.append(group[vid])
    if not candidates:raise DirectError(f'V5没有视频 {vid} 的模型; code={payload.get("code")}')
    output=[]
    seen=set()
    models=[]
    for entry in candidates:
        model=entry.get('video_model') or entry
        if isinstance(model,str):
            try:model=json.loads(model)
            except ValueError:continue
        if not isinstance(model,dict):continue
        models.append(model)
        fallback=model.get('fallback_api')
        if isinstance(fallback,dict):fallback=fallback.get('fallback_api','')
        if isinstance(fallback,str) and fallback.startswith('{'):
            try:fallback=json.loads(fallback).get('fallback_api','')
            except ValueError:pass
        if fetch_fallback and isinstance(fallback,str) and fallback.startswith('https://'):
            try:
                remote=fetch_fallback(fallback)
                fallback_data=((remote.get('video_info') or {}).get('data') or {})
                if isinstance(fallback_data,dict) and fallback_data.get('video_list'):
                    models.append(fallback_data)
            except (requests.RequestException,DirectError,ValueError,TypeError):
                # 回退源只是扩展清晰度，不覆盖主源能拿到的有效档位。
                pass
    for model in models:
        seed=b''
        if model.get('key_seed'):
            try:seed=b64decode(model['key_seed'])
            except (ValueError,base64.binascii.Error):pass
        video_list=model.get('video_list',[])
        infos=video_list.values() if isinstance(video_list,dict) else video_list if isinstance(video_list,list) else []
        for info in infos:
            if not isinstance(info,dict):continue
            if not include_bytevc2 and not _codec_ok(info):continue
            url=''
            for name in ('main_url','backup_url','backup_url_1','play_url'):
                text=info.get(name)
                if not isinstance(text,str) or not text:continue
                url=decrypt_spade_url(text,seed)
                if url.startswith(('https://','http://')):break
            if not url.startswith(('https://','http://')) or url in seen:continue
            seen.add(url)
            w,h=_metric(info,'vwidth'),_metric(info,'vheight')
            quality=min(w,h) if w>0 and h>0 else 0
            enc=info.get('encrypt_info') if isinstance(info.get('encrypt_info'),dict) else {}
            key=derive_spade_key(str(info.get('spade_a') or enc.get('spade_a') or ''))
            codec=str((info.get('video_meta') or {}).get('codec_type') if isinstance(info.get('video_meta'),dict) else info.get('codec_type') or '')
            output.append({'name':f'{quality}P' if quality else '未知','url':url,'key_hex':key,
                           'quality_height':quality,'width':w,'height':h,'codec':codec})
    output.sort(key=lambda x:(x['quality_height'],x['width'],x['height']),reverse=True)
    return {'video_url':output[0]['url'] if output else '',
            'key_hex':output[0]['key_hex'] if output else '', 'variants':output}


class DirectClient:
    """不访问本地 Rust HTTP；每个请求选择设备、实时生成签名，直连上游。"""
    def __init__(self,pool:DevicePool,*,timeout=(10,40),mock_origin=None):
        self.pool=pool
        self.timeout=timeout
        self.mock_origin=mock_origin

    def _url(self,url):
        if not self.mock_origin:return url
        u=urlsplit(url)
        return self.mock_origin.rstrip('/')+u.path+('?' +u.query if u.query else '')

    def request(self,url,*,method='GET',body=None,headers=None,sign=True,retries=2,device_app_id=None):
        last=None
        for attempt in range(retries):
            app_id=str(device_app_id or parse_qs(urlsplit(url).query).get('aid',['1967'])[0])
            dev=self.pool.get(app_id=app_id)
            target=url
            for k,v in [('device_id',dev['device_id']),('install_id',dev['install_id']),
                        ('secret_key',dev.get('secret_key','')),('cdid',dev.get('cdid','')),
                        ('openudid',dev.get('openudid') or dev['device_id'])]:
                target=target.replace('{'+k+'}',str(v))
            query=urlsplit(target).query
            hdr={'User-Agent':str(dev.get('user_agent') or DEFAULT_UA)}
            hdr.update(headers or {})
            if app_id=='8662':
                hdr['x-ss-dp']='8662'
                hdr['lc']='101'
                hdr['x-reading-request']=f"{int(time.time()*1000)}-{secrets.randbelow(2**31)}"
                if dev.get('ttreq'):
                    hdr['Cookie']=('passport_csrf_token=; passport_csrf_token_default=; '
                                   'store-region='+str(dev.get('store_region') or '')+'; '
                                   'store-region-src='+str(dev.get('store_region_src') or '')+'; '
                                   'install_id='+str(dev['install_id'])+'; '
                                   'ttreq='+str(dev['ttreq']))
            if sign:hdr.update(sign_headers(query,body,install_id=str(dev.get('install_id',''))))
            try:
                r=requests.request(method,self._url(target),data=body,headers=hdr,timeout=self.timeout)
                if r.status_code in (401,403):
                    self.pool.replace_rejected(dev['device_id'],app_id=app_id)
                    last=DirectError(f'上游 HTTP {r.status_code} 拒绝设备，已尝试池内替换或注册')
                    continue
                r.raise_for_status()
                j=_diagnostic_json(r, "通用API请求")
                if not isinstance(j,dict):raise DirectError('接口返回非JSON对象')
                if str(j.get('code')) in ('401','403'):
                    self.pool.replace_rejected(dev['device_id'],app_id=app_id)
                    last=DirectError('上游业务响应拒绝该设备，已尝试替换或注册')
                    continue
                message=str(j.get('message') or j.get('error') or '')
                failed=j.get('success') is False or j.get('code') not in (None,0,'0',200,'200')
                if failed:
                    if (app_id=='8662' and (dev.get('origin')=='local_generated' or not dev.get('ttreq'))
                            and attempt+1<retries and '已下架' in message):
                        # A local candidate is not an installed Phoenix app.
                        # Retry once with a genuine Phoenix registration,
                        # without interpreting this response as delisting.
                        self.pool.replace_rejected(dev['device_id'],app_id=app_id)
                        last=DirectError('红果匿名设备未注册，已重试正式设备')
                        continue
                    raise DirectError(f"上游业务码={j.get('code')}，信息={message}")
                self.pool.mark_verified(dev['device_id'])
                return j
            except (requests.RequestException,ValueError,DirectError) as exc:
                last=exc
                if attempt+1<retries:time.sleep(0.4*(attempt+1))
        raise DirectError(f'上游请求失败：{last}')

    def search(self,keyword:str,offset=0,count=10,tab_type=11):
        esc=quote_plus
        url=('https://api5-normal-sinfonlineb.fqnovel.com/reading/bookapi/search/tab/v?'
             + f'bookshelf_search_plan=4&offset={offset}&user_is_login=1&bookstore_tab=2&passback={offset}'
             + f'&query={esc(keyword)}&count={count}&search_source=1&clicked_content=search_history'
             + f'&use_lynx=false&use_correct=true&tab_type={quote_plus(str(tab_type))}'+SEARCH_SUFFIX)
        return self.request(url,headers={'User-Agent':DRAGON_UA})

    def series_heat_batch(self, series_ids):
        """Read actual heat from the short-drama batch-detail endpoint.

        The search tab usually omits heat. The player detail returns
        series_sub_title_list / hot_score, which are NOT series_play_cnt.
        """
        ids=list(dict.fromkeys(str(x).strip() for x in series_ids if str(x).strip()))
        if not ids:
            return {}
        query=VIDEO_DETAIL_URL.partition('?')[2]
        base='https://api5-normal-sinfonlineb.fqnovel.com'
        payload={
            'series_id': ','.join(ids),
            'dr_scene': 'player',
            'biz_param': {
                'detail_page_version':0,
                'need_all_video_definition':False,
                'need_mp4_align':False,
                'source':7,
                'use_os_player':False,
                'use_server_dns':False,
            },
        }
        headers={
            'User-Agent':VIDEO_DETAIL_UA,
            'Accept':'application/json; charset=utf-8,application/x-protobuf',
            'Content-Type':'application/json; charset=utf-8',
            'x-xs-from-web':'0',
            'sdk-version':'2',
        }
        errors=[]
        for route in (
            '/novel/player/multi_video_detail/player/v1',
            '/novel/player/multi_video_detail/v1/',
        ):
            try:
                result=self.request(base+route+'?'+query,method='POST',
                                    body=json_body(payload),headers=headers)
                data=result.get('data')
                if not isinstance(data,dict):
                    raise DirectError('批量详情没有返回 data')
                return data
            except (requests.RequestException, ValueError, TypeError, DirectError) as exc:
                errors.append(f'{route}: {exc}')
        raise DirectError('热度批量详情失败：'+'; '.join(errors))

    def video_series(self, series_id):
        """Use upstream video_detail/v1 first; retain previous fallback routes.

        Some content classes reject one scene while the same series remains
        available through another. Do not interpret an endpoint's error text
        as a reliable global delisting status.
        """
        series_id = str(series_id)
        query = VIDEO_DETAIL_URL.partition('?')[2]
        base = 'https://api5-normal-sinfonlineb.fqnovel.com'
        headers = {
            'User-Agent': VIDEO_DETAIL_UA,
            'Accept': 'application/json; charset=utf-8,application/x-protobuf',
            'Content-Type': 'application/json; charset=utf-8',
            'x-xs-from-web': '0',
            'sdk-version': '2',
        }
        biz = {
            'detail_page_version': 0,
            'need_all_video_definition': False,
            'need_mp4_align': False,
            'source': 7,
            'use_os_player': False,
            'use_server_dns': False,
        }
        player_body = {'series_id': series_id, 'dr_scene': 'player', 'biz_param': biz}
        preload_body = {'series_id': series_id, 'dr_scene': 'preload',
                        'biz_param': dict(biz, disable_digg_stat=False,
                                          disable_video_relate_book=False)}
        attempts = (
            ('/novel/player/multi_video_detail/player/v1', player_body),
            ('/novel/player/multi_video_detail/preload/v1', preload_body),
            ('/novel/player/multi_video_detail/v1/', player_body),
        )
        errors = []
        # The upstream ch6vip/novel-sound series detail route is video_detail/v1.
        # Prefer that original request and body. Leave the pre-existing alternate
        # routes as compatibility fallbacks for titles with different layouts.
        try:
            response = self.info(series_id)
            video = response.get('data', {}).get('video_data')
            rows = video.get('video_list') if isinstance(video, dict) else None
            if isinstance(rows, (list, dict)) and rows:
                return response
            errors.append('/novel/player/video_detail/v1/ (upstream): missing video_list')
        except (requests.RequestException, ValueError, TypeError, DirectError) as exc:
            errors.append('/novel/player/video_detail/v1/ (upstream): '+str(exc))
        # Original ch6vip build uses a 71332 detail fingerprint and the
        # original device pool, distinct from our working 73932 client.
        try:
            response=self.upstream_info(series_id)
            video=response.get('data',{}).get('video_data')
            rows=video.get('video_list') if isinstance(video,dict) else None
            if isinstance(rows,(list,dict)) and rows:
                return response
            errors.append('/novel/player/video_detail/v1/ (71332 upstream): missing video_list')
        except (requests.RequestException,ValueError,TypeError,DirectError) as exc:
            errors.append('/novel/player/video_detail/v1/ (71332 upstream): '+str(exc))
        for route, payload in attempts:
            try:
                response = self.request(base + route + '?' + query, method='POST',
                                        body=json_body(payload), headers=headers)
                data = response.get('data', {})
                record = data.get(series_id) if isinstance(data, dict) else None
                if not isinstance(record, dict):
                    record = data
                video = record.get('video_data') if isinstance(record, dict) else None
                rows = video.get('video_list') if isinstance(video, dict) else None
                if isinstance(rows, (list, dict)) and rows:
                    return response
                raise DirectError('响应没有有效 video_list')
            except (requests.RequestException, ValueError, TypeError, DirectError) as exc:
                errors.append(f'{route}: {exc}')
        # The official single-series detail endpoint can succeed even when
        # batch/preload scenes reject a title or a given anonymous device.
        for label, callable_request in (
            ('/novel/player/video_detail/v1/ (standard)', lambda: self.request(
                VIDEO_DETAIL_URL, method='POST', headers=headers,
                body=json_body({
                    'series_id': series_id,
                    'biz_param': {
                        'caller_scene': 'single_col',
                        'detail_page_version': 0,
                        'from_video_id': '',
                        'need_all_video_definition': False,
                        'need_mp4_align': False,
                        'source': 4,
                        'video_id_type': 1,
                    },
                }))),
        ):
            try:
                response = callable_request()
                video = response.get('data', {}).get('video_data')
                if isinstance(video, dict) and video.get('video_list'):
                    return response
                raise DirectError('单剧详情没有有效 video_list')
            except (requests.RequestException, ValueError, TypeError, DirectError) as exc:
                errors.append(f'{label}: {exc}')
        try:
            return self.web_series(series_id)
        except (requests.RequestException, ValueError, TypeError, DirectError) as exc:
            errors.append('官网 _ROUTER_DATA 详情: '+str(exc))
        raise DirectError('所有剧集目录来源均失败（不代表作品下架）：'
                          + '; '.join(errors))

    def web_series(self, series_id):
        """Read the public web detail page's ordered vid_list.

        Separate from the app's video_detail endpoints: a 101001 response from
        those endpoints does not establish that the public series has no videos.
        Shape is normalized to multi_video_detail so callers keep real indices.
        """
        series_id=str(series_id)
        if not series_id.isdecimal():
            raise DirectError('无效的剧集 ID')
        site='https://hongguoduanju.com'
        url=site+'/detail?'+urlencode({'series_id':series_id})
        headers={
            'User-Agent':('Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) '
                          'AppleWebKit/605.1.15 (KHTML, like Gecko) '
                          'Version/26.6 Mobile/15E148 Safari/604.1'),
            'Referer':site+'/',
            'Accept-Language':'zh-CN,zh;q=0.9',
        }
        last=None
        for attempt in range(3):
            try:
                response=requests.get(self._url(url),headers=headers,timeout=self.timeout)
                response.raise_for_status()
                html=response.text
                if len(html)>16*1024*1024:
                    raise DirectError('官网详情响应超过16MiB')
                start=html.find('_ROUTER_DATA')
                if start<0:
                    raise DirectError('官网页面没有 _ROUTER_DATA')
                start=html.find('{',start)
                if start<0:
                    raise DirectError('官网页面没有可解析的数据对象')
                root,_=json.JSONDecoder().raw_decode(html[start:])
                loader=root.get('loaderData') if isinstance(root,dict) else None
                if not isinstance(loader,dict):
                    raise DirectError('官网缺少 loaderData')
                info=next((x.get('seriesDetail') for x in loader.values()
                           if isinstance(x,dict) and isinstance(x.get('seriesDetail'),dict)),None)
                if not isinstance(info,dict):
                    raise DirectError('官网没有提供 seriesDetail')
                vid_list=info.get('vid_list')
                if not isinstance(vid_list,list) or not vid_list:
                    raise DirectError('官网没有提供 vid_list')
                ids=[str(vid) for vid in vid_list]
                if any(not vid.isdecimal() for vid in ids) or len(set(ids))!=len(ids):
                    raise DirectError('官网 vid_list ID 无效或重复')
                videos=[{'vid':vid,'vid_index':i,'title':f'第{i}集'}
                        for i,vid in enumerate(ids,1)]
                detail={
                    'series_id_str':series_id,
                    'series_title':str(info.get('series_name') or info.get('series_title') or series_id),
                    'series_intro':str(info.get('series_intro') or ''),
                    'episode_cnt':int(info.get('episode_cnt') or len(videos)),
                    'video_list':videos,
                    'hot_score':info.get('hot_score'),
                    'series_sub_title_list':info.get('series_sub_title_list') or [],
                }
                return {'code':0,'data':{series_id:{'video_data':detail}}}
            except (requests.RequestException, ValueError, TypeError, DirectError) as exc:
                last=exc
                if attempt<2:
                    time.sleep(.3*(attempt+1))
        raise DirectError('官网详情读取失败：'+str(last))

    def directory(self,series_id):
        esc=quote_plus
        url=('https://api5-normal-sinfonlineb.fqnovel.com/reading/bookapi/directory/all_items/v?'
             +f'book_type=0&item_data_list_md5=&catalog_data_md5=&book_id={esc(series_id)}'+DIRECTORY_SUFFIX)
        return self.request(url,headers={'User-Agent':'Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36'})

    def upstream_info(self, series_id):
        """Reproduce the original novel-sound video_detail request with its device pool.

        This is an isolated compatibility fallback; existing working 73932
        requests, scene variants, V5 signing and files are unchanged.
        """
        body=json_body({'series_id':str(series_id),'biz_param':{
            'device_level':3,'need_all_video_definition':True,
            'need_mp4_align':False,'source':5,
            'use_os_player':False,'video_id_type':1}})
        return self.request(
            UPSTREAM_DETAIL_URL,method='POST',body=body,device_app_id='1967',
            headers={'User-Agent':UPSTREAM_DETAIL_UA,
                     'Accept':'application/json; charset=utf-8,application/x-protobuf',
                     'Content-Type':'application/json','x-xs-from-web':'0',
                     'sdk-version':'2'})

    def info(self,series_id):
        body=json_body({'series_id':str(series_id),'biz_param':{'device_level':3,
            'need_all_video_definition':True,'need_mp4_align':False,'source':5,
            'use_os_player':False,'video_id_type':1}})
        return self.request(VIDEO_DETAIL_URL,method='POST',body=body,
                  headers={'User-Agent':VIDEO_DETAIL_UA,'Accept':'application/json; charset=utf-8,application/x-protobuf',
                  'Content-Type':'application/json','x-xs-from-web':'0','sdk-version':'2'})

    def _source_upstream_v5(self, video_id, *, include_bytevc2=False):
        """2026-12 实测协议路径；用同一正式注册的设备ID，不修改设备池。"""
        routes=(
            ('player_v1_device',
             'https://api5-normal-sinfonlinea.fqnovel.com/novel/player/multi_video_model/player/v1',
             'POST',1,'player'),
            ('preload_device',
             'https://reading.snssdk.com/novel/player/multi_video_model/preload/v1',
             'POST',4,'preload'),
            ('preload_backup',
             'https://api5-normal-sinfonlineb.fqnovel.com/novel/player/multi_video_model/preload/v1',
             'POST',4,'preload'),
            ('video_tab_device',
             'https://api5-normal-sinfonlineb.fqnovel.com/reading/bookapi/video_tab/multi_video_model/v1/',
             'GET',1,'tab'),
            ('video_tab_alt',
             'https://api5-normal-hl.fqnovel.com/reading/bookapi/video_tab/multi_video_model/v1/',
             'GET',1,'tab'),
        )
        failures=[]
        device=self.pool.get(app_id='8662')
        for route,base,method,level,scene in routes:
            try:
                if method=='POST':
                    payload={'biz_param':{'detail_page_version':0,'device_level':level,
                        'disable_digg_stat':False,'disable_video_relate_book':False,
                        'need_all_video_definition':True,'need_mp4_align':False,
                        'use_os_player':False,'use_server_dns':False,'video_platform':1024},
                        'mixed_video_id_map':{'1004':[str(video_id)]},'dr_scene':scene}
                    body=gzip.compress(json_body(payload))
                    extra=None
                else:
                    body=b''
                    extra={'video_id':str(video_id),'video_id_type':'0','device_level':str(level),
                           'need_all_video_definition':'1','need_mp4_align':'0',
                           'use_os_player':'0','video_platform':'1024','source':'0',
                           'from_video_id':''}
                url,headers=sign_v5(base,body,device,profile='device_74532',extra_query=extra)
                headers['Connection']='close'
                if method=='GET':
                    headers.pop('Content-Type',None)
                    headers.pop('Content-Encoding',None)
                    headers.pop('x-ss-stub',None)
                    response=requests.get(self._url(url),headers=headers,timeout=self.timeout)
                else:
                    response=requests.post(self._url(url),headers=headers,data=body,timeout=self.timeout)
                if response.status_code in (401,403):
                    raise DirectError(f'上游HTTP {response.status_code}，设备未获授权')
                response.raise_for_status()
                if not response.content:
                    raise DirectError('HTTP 200 但响应体为0字节')
                data=_diagnostic_json(response,'V5 '+route) if '_diagnostic_json' in globals() else response.json()
                if not isinstance(data,dict):raise DirectError('非JSON对象')
                if data.get('success') is False or data.get('code') not in (None,0,'0',200,'200'):
                    raise DirectError(f"业务响应 code={data.get('code')}, message={str(data.get('message') or data.get('error') or '')[:140]}")
                def fetch_fallback(fallback_url):
                    response=requests.get(self._url(fallback_url),headers={'User-Agent':
                        'com.xs.fm/632 (Linux; U; Android 15; zh_CN; 23049RAD8C; Build/AQ3A.250226.002)'},
                        timeout=self.timeout)
                    response.raise_for_status()
                    return response.json()
                parsed=parse_v5_sources(data,str(video_id),include_bytevc2=include_bytevc2,
                                        fetch_fallback=fetch_fallback)
                if not parsed.get('variants'):
                    raise DirectError('无兼容的视频档位')
                self.pool.mark_verified(device['device_id'])
                print(f'[drama-direct] V5 取流成功: {route}, 视频={video_id}',file=sys.stderr,flush=True)
                return parsed
            except (requests.RequestException, ValueError, DirectError) as exc:
                reason=f'{route}: {type(exc).__name__}: {exc}'
                failures.append(reason)
                print('[drama-direct] '+reason,file=sys.stderr,flush=True)
                if '未获授权' in str(exc):
                    break
        raise DirectError('视频取流失败: '+'; '.join(failures))

    def source(self,video_id,*,include_bytevc2=False):
        if not self.mock_origin:
            return self._source_upstream_v5(video_id,include_bytevc2=include_bytevc2)
        payload={'biz_param':{'detail_page_version':0,'device_level':1,
            'disable_digg_stat':False,'disable_video_relate_book':False,
            'need_all_video_definition':True,'need_mp4_align':False,'use_os_player':False,
            'use_server_dns':False,'video_platform':1024},'mixed_video_id_map':{'1004':[str(video_id)]},
            'dr_scene':'player'}
        body=gzip.compress(json_body(payload))
        base='https://api5-normal-sinfonlinea.fqnovel.com/novel/player/multi_video_model/player/v1'
        last=None
        for i in range(2):
            dev=self.pool.get(app_id='8662')
            url,headers=sign_v5(base,body,dev)
            headers['x-ss-dp']='8662'
            headers['lc']='101'
            if dev.get('ttreq'):
                headers['Cookie']=('passport_csrf_token=; passport_csrf_token_default=; '
                                   'store-region='+str(dev.get('store_region') or '')+'; '
                                   'store-region-src='+str(dev.get('store_region_src') or '')+'; '
                                   'install_id='+str(dev['install_id'])+'; '
                                   'ttreq='+str(dev['ttreq']))
            try:
                response=requests.post(self._url(url),headers=headers,data=body,timeout=self.timeout)
                if response.status_code in (401,403):
                    self.pool.replace_rejected(dev['device_id'],app_id='8662')
                    raise DirectError('V5设备鉴权失败，已尝试替换或注册')
                response.raise_for_status()
                data=_diagnostic_json(response, "V5视频取流")
                if not isinstance(data,dict):raise DirectError('V5没有返回JSON对象')
                if str(data.get('code')) in ('401','403'):
                    self.pool.replace_rejected(dev['device_id'],app_id='8662')
                    raise DirectError('V5业务响应拒绝设备，已尝试替换或注册')
                if data.get('success') is False or data.get('code') not in (None,0,'0',200,'200'):
                    raise DirectError(str(data.get('message') or data.get('error') or data.get('code')))
                self.pool.mark_verified(dev['device_id'])
                def fetch_fallback(url):
                    # 官方 fallback_api 为不带请求签名的 https JSON 地址。
                    response=requests.get(self._url(url),headers={'User-Agent':
                         'com.xs.fm/632 (Linux; U; Android 15; zh_CN; 23049RAD8C; Build/AQ3A.250226.002)'},
                         timeout=self.timeout)
                    response.raise_for_status()
                    result=_diagnostic_json(response, "V5 fallback_api")
                    if not isinstance(result,dict):raise DirectError('fallback 非JSON')
                    return result
                result=parse_v5_sources(data,str(video_id),include_bytevc2=include_bytevc2,
                                        fetch_fallback=fetch_fallback)
                if not result['variants']:
                    raise DirectError('V5未返回兼容的清晰度流，可能需要官方的 fallback_api 支路')
                return result
            except (requests.RequestException,ValueError,DirectError) as exc:
                last=exc
                print(f'[drama-direct] 视频取流 id={video_id}, attempt={i+1}/2, '
                      f'{type(exc).__name__}: {exc}', file=sys.stderr, flush=True)
                if i==0:time.sleep(.5)
        raise DirectError(f'视频取流失败: {last}')
