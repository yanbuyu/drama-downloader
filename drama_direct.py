#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""红果短剧直连上游的 Python 客户端 (GPL-3.0)，无需什锦铺 App/Rust/Frida。
移植自 https://github.com/ch6vip/novel-sound 的注册、搜索、目录、详情和 V5 取流。
按原协议处理上游的内容响应；错误回包保留真实失败状态。
"""
from __future__ import annotations

import asyncio
import base64
import gzip
import hashlib
import json
import os
import sys
import random
import re
import secrets
import string
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qs, quote, quote_plus, urlencode, urljoin, urlsplit, urlunsplit

import requests
from urllib3.util import Timeout as _HTTPTimeout
from drama_sign import aes_cbc_enc, aes_cbc_dec, pad16, sign_headers
from drama_v5 import sign_v5
from drama_search import HongguoSearchClient, SearchError
from drama_profiles import (DETAIL_APP, DETAIL_COMPAT, DIRECTORY_APP, PLAYBACK_V5,
                            guest_cookie_header, registered_cookie_fields)

TT_FIXED=base64.b64decode('TdTC5rgxYgkOUrPHpnM7pByyRiuCmrWKGWs521cXdST0m69/COjWjSanLjfBqVovHwWlGJKu8pSXMrYqOKrdWA==')
SPADE_CONSTANTS=bytes([77,212,194,230,184,49,98,9,14,82,179,199,166,115,59,164,28,178,70,43,130,154,181,138,25,107,57,219,87,23,117,36,244,155,175,127,8,232,214,141,38,167,46,55,193,169,90,47,31,5,165,24,146,174,242,148,151,50,182,42,56,170,221,88])
DEFAULT_UA='com.dragon.read/66732 (Linux; U; Android 10; zh_CN; Pixel 4 XL; Build/QD1A.190821.007;tt-ok/3.12.13.4-tiktok)'
DRAGON_UA='com.dragon.read/65132 (Linux; U; Android 10; zh_CN; MI 12; Build/MMB29M; Cronet/TTNetVersion:9ac8d95c 2024-11-25 QuicVersion:3f326df4 2024-11-14)'
VERSION = DIRECTORY_APP.version_code
VIDEO_DETAIL_UA = DETAIL_APP.user_agent
VIDEO_DETAIL_URL = (
    'https://api5-normal-sinfonlineb.fqnovel.com/novel/player/video_detail/v1/?iid={install_id}'
    '&device_id={device_id}'
    '&ac=wifi'
    f'&channel={DETAIL_APP.channel}'
    f'&aid={DETAIL_APP.app_id}'
    '&app_name=novelread'
    f'&version_code={DETAIL_APP.version_code}'
    f'&version_name={DETAIL_APP.version_name}'
    '&device_platform=android'
    '&os=android'
    '&ssmix=a'
    f'&device_type={DETAIL_APP.device_type}'
    f'&device_brand={DETAIL_APP.device_brand}'
    '&language=zh'
    f'&os_api={DETAIL_APP.os_api}'
    f'&os_version={DETAIL_APP.os_version}'
    f'&manifest_version_code={DETAIL_APP.version_code}'
    '&resolution=1200*2670'
    '&dpi=460'
    f'&update_version_code={DETAIL_APP.version_code}'
    '&host_abi=arm64-v8a'
    '&dragon_device_type=phone'
    f'&pv_player={DETAIL_APP.version_code}'
    '&compliance_status=0'
    '&need_personal_recommend=1'
    '&player_so_load=1'
    '&is_android_pad_screen=0'
)
# Exact detail identity/body copied from ch6vip/novel-sound rust/src/endpoints/base.rs
# Used only when the current working client detail configuration has no episodes.
UPSTREAM_DETAIL_URL = (
    'https://api5-normal-sinfonlineb.fqnovel.com/novel/player/video_detail/v1/?iid={install_id}'
    '&device_id={device_id}'
    '&ac=wifi'
    f'&channel={DETAIL_COMPAT.channel}'
    f'&aid={DETAIL_COMPAT.app_id}'
    '&app_name=novelread'
    f'&version_code={DETAIL_COMPAT.version_code}'
    f'&version_name={DETAIL_COMPAT.version_name}'
    '&device_platform=android'
    '&os=android'
    '&ssmix=a'
    f'&device_type={DETAIL_COMPAT.device_type}'
    f'&device_brand={DETAIL_COMPAT.device_brand}'
    '&language=zh'
    f'&os_api={DETAIL_COMPAT.os_api}'
    f'&os_version={DETAIL_COMPAT.os_version}'
    f'&manifest_version_code={DETAIL_COMPAT.version_code}'
    '&resolution=1280*2772'
    '&dpi=520'
    f'&update_version_code={DETAIL_COMPAT.version_code}'
    '&host_abi=arm64-v8a'
    '&dragon_device_type=phone'
    f'&pv_player={DETAIL_COMPAT.version_code}'
    '&compliance_status=0'
    '&need_personal_recommend=1'
    '&player_so_load=1'
    '&is_android_pad_screen=0'
)
UPSTREAM_DETAIL_UA = DETAIL_COMPAT.user_agent
DIRECTORY_SUFFIX = (
    ''
    '&book_info_md5='
    '&need_version=true'
    '&device_id={device_id}'
    '&ac=wifi'
    f'&channel={DIRECTORY_APP.channel}'
    f'&aid={DIRECTORY_APP.app_id}'
    '&app_name=novelapp'
    f'&version_code={DIRECTORY_APP.version_code}'
    f'&version_name={DIRECTORY_APP.version_name}'
    '&device_platform=android'
    '&os=android'
    '&ssmix=a'
    f'&device_type={DIRECTORY_APP.device_type}'
    f'&device_brand={DIRECTORY_APP.device_brand}'
    '&language=zh'
    f'&os_api={DIRECTORY_APP.os_api}'
    f'&os_version={DIRECTORY_APP.os_version}'
    f'&manifest_version_code={DIRECTORY_APP.version_code}'
    '&resolution=1080*1920'
    '&dpi=480'
    f'&update_version_code={DIRECTORY_APP.version_code}'
    f'&pv_player={DIRECTORY_APP.version_code}'
    '&='
    '&need_personal_recommend=1'
    '&player_so_load=1'
    '&is_android_pad_screen=0'
    '&host_abi=arm64-v8a'
    '&dragon_device_type=phone'
    '&rom_version=FRD-AL10+8.0.0.556%28C00%29'
    '&compliance_status=0'
)
SEARCH_SUFFIX=('&tab_name=store&pad_column_cover=0&is_first_enter_search=false&iid={install_id}'
    '&device_id={device_id}&ac=wifi&channel=xiaomi_1967_64&aid=1967&app_name=novelapp'
    '&version_code=65132&version_name=6.5.1.32&device_platform=android&os=android&ssmix=a'
    '&device_type=FRD-AL10&device_brand=honor&language=zh&os_api=28&os_version=9'
    '&manifest_version_code=65132&resolution=1080%2A1920&dpi=480&update_version_code=65132'
    '&pv_player=65132&gender=2&need_personal_recommend=1&player_so_load=1&is_android_pad_screen=0'
    '&host_abi=arm64-v8a&dragon_device_type=phone&rom_version=FRD-AL10%2B8.0.0.556%28C00%29&compliance_status=0')


class DirectError(RuntimeError):
    pass


def _empty_playback_response_message(response, video_id):
    """只输出安全的响应元数据，不记录 URL、请求头、令牌或设备标识。"""
    def header(name):
        value = str(response.headers.get(name) or '未提供')
        return ' '.join(value.split())[:100]

    history = '>'.join(str(item.status_code) for item in response.history) or '无'
    return (
        f'HTTP {response.status_code}，响应体 0 字节；视频={video_id}；'
        f'Content-Length={header("Content-Length")}；'
        f'Content-Type={header("Content-Type")}；'
        f'Content-Encoding={header("Content-Encoding")}；'
        f'Transfer-Encoding={header("Transfer-Encoding")}；'
        f'Redirect={history}'
    )


def _playback_request_summary(response, expected_method, expected_body):
    """只比较已发出的请求结构，绝不输出 URL、请求凭据或原始正文。"""
    request=getattr(response,'request',None)
    if request is None:
        return '请求校验=无已发送请求信息'
    headers=request.headers
    raw=request.body
    size=len(raw) if isinstance(raw,(bytes,bytearray)) else (0 if raw is None else None)
    if raw is None:
        same_body=not expected_body
    elif size is None:
        same_body=False
    else:
        same_body=(raw==expected_body)
    raw_length=str(headers.get('Content-Length') or '')
    declared=(int(raw_length) if raw_length.isascii() and raw_length.isdecimal()
              and len(raw_length)<=12 else None)
    valid_len=(declared==size) if raw_length else (size==0)
    media=str(headers.get('Content-Type') or '').split(';',1)[0].strip().lower()
    media=('无' if not media else 'JSON' if media=='application/json'
           else '二进制' if media=='application/octet-stream' else '其他')
    encoding=str(headers.get('Content-Encoding') or '').strip().lower()
    encoding=('无' if not encoding else 'gzip' if encoding=='gzip'
              else 'identity' if encoding=='identity' else '其他')
    gzip_body=bool(size and raw[:2]==b'\x1f\x8b')
    gzip_ok=(encoding=='gzip')==gzip_body if size is not None else False
    match=lambda ok: '一致' if ok else '不一致'
    return (f'请求校验=方法{match(request.method==expected_method)}，'
            f'请求体{size if size is not None else "未知"}字节/内容{match(same_body)}，'
            f'长度{match(valid_len)}，类型={media}，编码={encoding}/{match(gzip_ok)}')


class CatalogAuthorizationStopped(DirectError):
    """目录明确返回全局限流或全部设备均无法获取授权。"""


class _PlaybackRequestStopped(DirectError):
    """取流因上游拒绝、共享暂停或本地时限而停止。"""


def _playback_http_response(send):
    """每个既有入口只派发一次；不对已收到的 HTTP 200 空响应原样复探。"""
    response = send()
    if response.status_code in (401, 403):
        raise _PlaybackRequestStopped(f'上游 HTTP {response.status_code}，未获授权，不再尝试')
    if response.status_code == 429:
        raise _PlaybackRequestStopped('上游 HTTP 429，请求受限，不再尝试')
    response.raise_for_status()
    return response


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
    """Register a com.phoenix.read guest using the same app identity as video detail."""
    info={'cdid':str(uuid.uuid4()),'openudid':secrets.token_hex(8),
          'clientudid':str(uuid.uuid4()),'oaid':str(uuid.uuid4()),
          'req_id':str(uuid.uuid4())}
    now=int(time.time()*1000)
    oa={'req_id':info['oaid'],'hw_id_version_code':'0','take_ms':'6',
        'is_track_limited':'false','query_times':'1','id':info['oaid'],
        'time':str(now-200)}
    head={
        'display_name':'红果免费短剧','update_version_code':int(DETAIL_APP.version_code),
        'manifest_version_code':int(DETAIL_APP.version_code),'app_version_minor':DETAIL_APP.version_name,
        'aid':int(DETAIL_APP.app_id),'channel':DETAIL_APP.channel,'package':'com.phoenix.read',
        'app_version':DETAIL_APP.version_name,'version_code':int(DETAIL_APP.version_code),
        'os':'Android','os_version':DETAIL_APP.os_version,'os_api':int(DETAIL_APP.os_api),
        'device_model':DETAIL_APP.device_type,'device_brand':DETAIL_APP.device_brand,
        'device_manufacturer':DETAIL_APP.device_brand,'cpu_abi':'arm64-v8a',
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
    ua=DETAIL_APP.user_agent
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
    cookie_fields=registered_cookie_fields(getattr(response,'cookies',None),install_id)
    return {'device_id':device_id,'install_id':install_id,'cdid':info['cdid'],
            **cookie_fields,
            'openudid':info['openudid'],'app_id':'8662','app_name':'novelread',
            'registered_version_code':DETAIL_APP.version_code,'version_name':DETAIL_APP.version_name,
            'channel':DETAIL_APP.channel,'device_type':DETAIL_APP.device_type,
            'os_version':DETAIL_APP.os_version,'user_agent':ua,'origin':'server_registered',
            'server_verified':False,'status':'active',
            'fail_count':0,'cooldown_until':0,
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
            'fail_count':0,'cooldown_until':0,
            'created_time':time.strftime('%Y-%m-%d %H:%M:%S')}


def generate_local_device(app_id='1967') -> dict:
    """Create a local device identity to try before server registration."""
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
        'fail_count': 0,
        'cooldown_until': 0,
        'user_agent': VIDEO_DETAIL_UA if phoenix else DRAGON_UA,
        'created_time': time.strftime('%Y-%m-%d %H:%M:%S'),
    }


class DevicePool:
    """可导入什锦铺原始 JSON 池，支持健康度冷却、自动淘汰换新、懒注册与线程安全落盘。"""
    def __init__(self,path:str,desired=5,mock_origin=None,*,playback_observer=None):
        self.path=Path(path)
        self.desired=desired
        self.mock_origin=mock_origin
        self._playback_observer=playback_observer
        self._lock=threading.RLock()
        # 按 (应用, 用途) 分开轮询，不把游标写入 JSON。
        self._seq_by_scope={}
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
                device.setdefault('app_id','8662' if str(device.get('registered_version_code')) in ('73932','71332','74332','74532') else '1967')
                device.setdefault('fail_count', 0)
                device.setdefault('cooldown_until', 0)

    def _save(self):
        output={'android':self._devices,'last_update':time.strftime('%Y-%m-%d %H:%M:%S')}
        temp=None
        try:
            with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=self.path.parent,
                    prefix=f'.{self.path.name}.',suffix='.tmp',delete=False) as f:
                temp=Path(f.name)
                json.dump(output,f,ensure_ascii=False,indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp,self.path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)

    def ensure(self, count=None, *, app_id='1967'):
        """Fill the app-specific device cache; Phoenix always uses real registrations."""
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
                    device=register_device(mock_origin=self.mock_origin,app_id='8662')
                    if not str(device.get('device_id','')).strip() or not str(device.get('install_id','')).strip():
                        raise DirectError('红果设备注册未返回有效设备ID')
                    device=dict(device)
                    device['app_id']='8662'
                    device['origin']='server_registered'
                    device.setdefault('status','active')
                    device.setdefault('server_verified',False)
                    device.setdefault('fail_count',0)
                    device.setdefault('cooldown_until',0)
                    if any(d['device_id']==device['device_id'] for d in self._devices):
                        raise DirectError('红果设备注册返回重复设备ID')
                    self._devices.append(device)
                    self._save()
                return len(active())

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
                device.setdefault('fail_count',0)
                device.setdefault('cooldown_until',0)
                self._devices.append(device)
                self._save()
            return len(self._devices)

    def _available_devices(self, app_id: str, now=None):
        now = time.time() if now is None else now
        app_id = str(app_id)
        if app_id == '8662':
            candidates = [
                d for d in self._devices
                if str(d.get('app_id', '1967')) == '8662'
                and d.get('origin') == 'server_registered'
                and d.get('status', 'active') == 'active'
                and float(d.get('cooldown_until', 0)) <= now
            ]
        else:
            candidates = [
                d for d in self._devices
                if str(d.get('app_id', '1967')) == app_id
                and d.get('status', 'active') == 'active'
                and float(d.get('cooldown_until', 0)) <= now
            ]
        # 优先分配已验证且历史失败次数最少的设备
        candidates.sort(key=lambda d: (int(d.get('fail_count', 0)), not bool(d.get('server_verified', False))))
        return candidates

    def peek_playback(self):
        """Return the next playback record without registering or updating counts."""
        with self._lock:
            same=self._available_devices('8662')
            return dict(same[0]) if same else None

    def get(self, app_id='1967', *, purpose='general'):
        """按健康度与冷却状态调度设备；无可用且未达上限时懒注册补位。"""
        app_id=str(app_id)
        scope=(app_id,purpose)
        with self._lock:
            if app_id=='8662':
                same=self._available_devices('8662')
                if not same:
                    total_8662=[d for d in self._devices if str(d.get('app_id','1967'))=='8662']
                    if len(total_8662) < self.desired:
                        # 懒加载注册 1 台，避免一次性注册多台引发同 IP 风控
                        self.ensure(len(total_8662) + 1, app_id='8662')
                        same=self._available_devices('8662')
                    if not same:
                        raise _PlaybackRequestStopped(
                            f'设备池中所有 {len(total_8662)} 台 8662 设备均处于风控冷却中，暂不注册新设备'
                        )
            else:
                same=self._available_devices(app_id)
                if not same:
                    total_app=[d for d in self._devices if str(d.get('app_id','1967'))==app_id]
                    if len(total_app) < self.desired:
                        self.ensure(len(total_app) + 1, app_id=app_id)
                        same=self._available_devices(app_id)
                    if not same:
                        device=generate_local_device(app_id=app_id)
                        self._devices.append(device)
                        self._save()
                        same=[device]

            if app_id=='8662' and purpose=='playback':
                # 粘性使用当前最健康的可用设备，直到它触发冷却/淘汰才切换
                device=same[0]
            else:
                seq=self._seq_by_scope.get(scope,0)
                device=same[seq%len(same)]
                self._seq_by_scope[scope]=seq+1

            device['use_count']=int(device.get('use_count',0))+1
            if app_id=='8662' and purpose=='playback' and self._playback_observer is not None:
                self._playback_observer(dict(device))
            return dict(device)

    def mark_verified(self, device_id):
        with self._lock:
            for device in self._devices:
                if device['device_id']==device_id:
                    changed=(not device.get('server_verified')
                             or int(device.get('fail_count',0)) > 0
                             or float(device.get('cooldown_until',0)) > 0)
                    device['server_verified']=True
                    device['fail_count']=0
                    device['cooldown_until']=0
                    if changed:
                        self._save()
                    break

    def report_failure(self, device_id, *, hard_ban=False, cooldown_sec=1800):
        """设备遇阻反馈：软风控进冷却并切备用设备，硬封禁或累计3次失败直接淘汰。"""
        with self._lock:
            for idx, device in enumerate(self._devices):
                if device['device_id'] != device_id:
                    continue
                fails = int(device.get('fail_count', 0)) + 1
                device['fail_count'] = fails
                if hard_ban or fails >= 3:
                    self._devices.pop(idx)
                    print(f'[device-pool] 设备 {device_id} 已彻底失效（累计失败 {fails} 次），已自动淘汰',
                          file=sys.stderr, flush=True)
                else:
                    device['cooldown_until'] = time.time() + cooldown_sec
                    print(f'[device-pool] 设备 {device_id} 触发风控，冷却 {cooldown_sec}s 并切换备用设备',
                          file=sys.stderr, flush=True)
                self._save()
                return

    def replace_rejected(self, device_id, app_id='1967'):
        """兼容旧接口：立即淘汰指定设备并返回可用替换设备。"""
        app_id=str(app_id)
        with self._lock:
            self.report_failure(device_id, hard_ban=True)
            return self.get(app_id=app_id)

    def status(self):
        now = time.time()
        with self._lock:
            return [{
                'device_id': d['device_id'],
                'status': 'cooldown' if float(d.get('cooldown_until', 0)) > now else d.get('status', 'active'),
                'app_id': d.get('app_id', '1967'),
                'origin': d.get('origin', 'existing'),
                'server_verified': bool(d.get('server_verified', False)),
                'fail_count': int(d.get('fail_count', 0)),
                'cooldown_remaining_sec': max(0, int(float(d.get('cooldown_until', 0)) - now)),
                'use_count': d.get('use_count', 0),
            } for d in self._devices]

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


_PLAYBACK_TIME_BUDGET = 45.0
_PLAYBACK_QUEUE_BUDGET = 90.0
_PLAYBACK_EMPTY_EPISODE_LIMIT = 2


class _PlaybackBudget:
    """首次派发才开始取流计时；后续共享锁和发送间隔另计入累计排队预算。"""

    def __init__(self, seconds=_PLAYBACK_TIME_BUDGET, *,
                 queue_limit=_PLAYBACK_QUEUE_BUDGET, clock=time.monotonic):
        self.clock=clock
        self.started=clock()
        self.seconds=seconds
        self.queue_limit=queue_limit
        self.first_sent=None
        self.queue_at_first_send=0.0
        self.queue_seconds=0.0
        self.request_seconds=0.0
        self.request_count=0

    def begin_request(self, now):
        if self.first_sent is None:
            self.first_sent=now
            self.queue_at_first_send=self.queue_seconds
        self.request_count+=1

    def remaining(self):
        remaining=self.seconds
        if self.first_sent is not None:
            active=self.clock()-self.first_sent-(self.queue_seconds-self.queue_at_first_send)
            remaining-=max(0.0,active)
        if remaining<=0:
            raise _PlaybackRequestStopped('本集取流时限已到，不再发送请求')
        return remaining

    def queue_remaining(self):
        remaining=self.queue_limit-self.queue_seconds
        if remaining<=0:
            raise _PlaybackRequestStopped('本集累计排队时限已到，未发送请求')
        return remaining


class _PlaybackCooldown:
    """Per-project cooldown, independent of the device pool; contains only time markers."""

    def __init__(self, path, *, wall=time.time):
        self.path=Path(path)
        self.wall=wall
        self._until_ms=0

    def remaining(self):
        now=int(self.wall()*1000)
        try:
            files=list(self.path.glob('until-*.json'))
        except OSError:
            raise _PlaybackRequestStopped('无法读取取流冷却状态，已停止取流') from None
        for marker in files:
            suffix=marker.stem[6:]
            if not (suffix.isascii() and suffix.isdecimal() and len(suffix)<=25):
                continue
            until=int(suffix)
            if until>now:
                self._until_ms=max(self._until_ms,until)
            else:
                try:
                    marker.unlink(missing_ok=True)
                except OSError:
                    pass
        return max(0,(self._until_ms-now+999)//1000)

    def record(self, retry_after):
        now=int(self.wall()*1000)
        raw=str(retry_after or '').strip()
        until=now+60000
        if raw.isascii() and raw.isdecimal():
            until=now+int(raw[:20])*1000
        elif raw:
            try:
                value=parsedate_to_datetime(raw)
                if value.tzinfo is not None:
                    until=max(now,int(value.timestamp()*1000))
            except (ValueError, TypeError, OverflowError, OSError):
                pass
        self._until_ms=max(self._until_ms,until)
        self.path.mkdir(parents=True,exist_ok=True)
        marker=self.path/f'until-{until}.json'
        tmp=self.path/f'.cooldown-{uuid.uuid4().hex}.tmp'
        try:
            tmp.write_text(json.dumps({'until_epoch_ms':until}),encoding='utf8')
            os.replace(tmp,marker)
        finally:
            tmp.unlink(missing_ok=True)


class _PlaybackRequestGate:
    """Only pace playback metadata; video file transfers keep their own parallelism."""

    def __init__(self, *, interval=3.0, clock=time.monotonic, sleep=time.sleep, cooldown=None):
        self._lock=threading.RLock()
        self._interval=interval
        self._clock=clock
        self._sleep=sleep
        self._next=0.0
        self._stop_reason=None
        self._cooldown=cooldown
        self._empty_episodes=set()

    def note_episode(self, video_id, *, all_empty):
        """仅完整跑完多台设备候选且全为 HTTP 200 空响应的不同集计数。"""
        with self._lock:
            if self._stop_reason is not None:
                return
            if not all_empty:
                self._empty_episodes.clear()
                return
            self._empty_episodes.add(str(video_id))
            if len(self._empty_episodes)>=_PLAYBACK_EMPTY_EPISODE_LIMIT:
                self._stop_reason=(
                    f'连续 {len(self._empty_episodes)} 集切换备用设备后仍全部返回 HTTP 200 空响应；'
                    '本次运行停止发新的取流请求'
                )
                print('[drama-direct] '+self._stop_reason,file=sys.stderr,flush=True)

    def check(self):
        if self._stop_reason is not None:
            raise _PlaybackRequestStopped(self._stop_reason)
        remaining=self._cooldown.remaining() if self._cooldown is not None else 0
        if remaining:
            raise _PlaybackRequestStopped(f'上次取流 HTTP 429 的冷却还剩 {remaining} 秒，本次不发取流请求')

    @contextmanager
    def turn(self,budget):
        self.check()
        start=self._clock()
        acquired=self._lock.acquire(timeout=budget.queue_remaining())
        budget.queue_seconds+=self._clock()-start
        if not acquired:
            raise _PlaybackRequestStopped('本集取流排队超时，未发送请求')
        try:
            self.check()
            budget.queue_remaining()
            budget.remaining()
            yield
        finally:
            self._lock.release()

    def send(self,request,budget,base_timeout):
        with self.turn(budget):
            delay=self._next-self._clock()
            if delay>0:
                if delay>=budget.queue_remaining():
                    raise _PlaybackRequestStopped('本集累计排队余量不足以等待发送间隔，未发送请求')
                start=self._clock()
                self._sleep(delay)
                budget.queue_seconds+=self._clock()-start
            self.check()
            budget.queue_remaining()
            remaining=budget.remaining()
            self._next=self._clock()+self._interval
            connect,read=base_timeout if isinstance(base_timeout,tuple) else (base_timeout,base_timeout)
            timeout=_HTTPTimeout(total=remaining,
                                 connect=min(remaining,connect) if connect is not None else remaining,
                                 read=min(remaining,read) if read is not None else remaining)
            start=self._clock()
            budget.begin_request(start)
            try:
                response=request(timeout)
            finally:
                budget.request_seconds+=self._clock()-start
            if response.status_code==429:
                self.rate_limited(response.headers.get('Retry-After'), 'HTTP 429')
            budget.remaining()
            return response

    def rate_limited(self, retry_after, status):
        with self._lock:
            self._stop_reason=f'上游 {status}，本次运行停止发新的取流请求'
            if self._cooldown is not None:
                try:
                    self._cooldown.record(str(retry_after or ''))
                    self._stop_reason+='；冷却已保存'
                except OSError:
                    self._stop_reason+='；无法保存跨进程冷却'
            raise _PlaybackRequestStopped(self._stop_reason)


class DirectClient:
    """不访问本地 Rust HTTP；每个请求选择设备、实时生成签名，直连上游。"""
    def __init__(self,pool:DevicePool,*,timeout=(10,40),mock_origin=None):
        self.pool=pool
        self.timeout=timeout
        self.mock_origin=mock_origin
        self._search_client=HongguoSearchClient(pool,timeout=timeout,mock_origin=mock_origin)
        self._playback_session=requests.Session()
        self._playback_gate=_PlaybackRequestGate(
            cooldown=None if mock_origin else _PlaybackCooldown(
                Path(__file__).resolve().with_name('.playback_cooldown')))

    def close(self):
        """释放取流连接池。应在所有取流任务结束后调用。"""
        self._playback_session.close()

    def _send_playback_http(self,method,url,*,headers,timeout,body=None):
        """复用同主机连接，不把上一次请求的 Cookie 带到下次。调用方持有取流锁。"""
        headers={k:v for k,v in headers.items() if k.lower()!='connection'}
        try:
            return self._playback_session.request(
                method,self._url(url),headers=headers,data=body,timeout=timeout)
        finally:
            self._playback_session.cookies.clear()

    def _url(self,url):
        if not self.mock_origin:return url
        u=urlsplit(url)
        return self.mock_origin.rstrip('/')+u.path+('?' +u.query if u.query else '')

    def request(self,url,*,method='GET',body=None,headers=None,sign=True,retries=2,device_app_id=None,
                catalog=False):
        last=None
        for attempt in range(retries):
            app_id=str(device_app_id or parse_qs(urlsplit(url).query).get('aid',['1967'])[0])
            try:
                dev=self.pool.get(app_id=app_id)
            except _PlaybackRequestStopped as exc:
                raise CatalogAuthorizationStopped(str(exc)) from exc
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
                cookie=guest_cookie_header(target,dev,enabled=DETAIL_APP.send_guest_cookie)
                if cookie:
                    hdr['Cookie']=cookie
            if sign:hdr.update(sign_headers(query,body,install_id=str(dev.get('install_id',''))))
            try:
                r=requests.request(method,self._url(target),data=body,headers=hdr,timeout=self.timeout)
                if r.status_code==429:
                    raise CatalogAuthorizationStopped('上游 HTTP 429，请求受限，停止重试')
                if r.status_code in (401,403):
                    is_local=(app_id=='1967' and dev.get('origin')=='local_generated')
                    self.pool.report_failure(dev['device_id'],hard_ban=is_local)
                    last=DirectError(f'上游 HTTP {r.status_code}，已切换设备')
                    continue
                r.raise_for_status()
                j=_diagnostic_json(r, "通用API请求")
                if not isinstance(j,dict):raise DirectError('接口返回非JSON对象')
                code=str(j.get('code'))
                if code=='429':
                    raise CatalogAuthorizationStopped('上游业务码 429，请求受限，停止重试')
                if code in ('401','403'):
                    is_local=(app_id=='1967' and dev.get('origin')=='local_generated')
                    self.pool.report_failure(dev['device_id'],hard_ban=is_local)
                    last=DirectError(f'上游业务码 {code}，已切换设备')
                    continue
                message=str(j.get('message') or j.get('error') or '')
                failed=j.get('success') is False or j.get('code') not in (None,0,'0',200,'200')
                if failed:
                    raise DirectError(f"上游业务码={j.get('code')}，信息={message}")
                self.pool.mark_verified(dev['device_id'])
                return j
            except CatalogAuthorizationStopped:
                raise
            except (requests.RequestException,ValueError,DirectError) as exc:
                last=exc
                if attempt+1<retries:time.sleep(0.4*(attempt+1))
        raise DirectError(f'上游请求失败：{last}')

    def search(self,keyword:str,offset=0,count=20,tab_type='all',*,source='auto'):
        """移植自 N3urda/hongguoTV：App 签名搜索 / 官网搜索回退 / 444 自动切换。"""
        keyword=keyword.strip()
        if not keyword or count<1 or offset<0 or offset%count:
            raise DirectError('无效的关键词或搜索分页偏移量')
        page=(offset//count)+1
        try:
            page_res=self._search_client.search(keyword,page=page,tab_type=tab_type,source=source)
        except SearchError as exc:
            raise DirectError(str(exc)) from exc
        return {
            'data': {
                'items': [item.to_dict() for item in page_res.items],
                'has_more': page_res.has_more,
                'search_id': page_res.search_id,
                'passback': page_res.passback,
                'next_offset': page_res.next_offset,
            }
        }

    def search_suggestions(self,keyword:str)->list[str]:
        """移植自 N3urda/hongguoTV：搜索联想词接口。"""
        try:
            return self._search_client.search_suggestions(keyword)
        except SearchError as exc:
            raise DirectError(str(exc)) from exc

    def series_heat_batch(self, series_ids):
        """Read actual heat from the short-drama batch-detail endpoint."""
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
                if isinstance(exc,CatalogAuthorizationStopped):
                    raise
                errors.append(f'{route}: {exc}')
        raise DirectError('热度批量详情失败：'+'; '.join(errors))

    def video_series(self, series_id):
        """Use upstream video_detail/v1 first; retain previous fallback routes."""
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
        try:
            response = self.info(series_id)
            video = response.get('data', {}).get('video_data')
            rows = video.get('video_list') if isinstance(video, dict) else None
            if isinstance(rows, (list, dict)) and rows:
                return response
            errors.append('/novel/player/video_detail/v1/ (upstream): missing video_list')
        except CatalogAuthorizationStopped:
            raise
        except (requests.RequestException, ValueError, TypeError, DirectError) as exc:
            errors.append('/novel/player/video_detail/v1/ (upstream): '+str(exc))
        try:
            response=self.upstream_info(series_id)
            video=response.get('data',{}).get('video_data')
            rows=video.get('video_list') if isinstance(video,dict) else None
            if isinstance(rows,(list,dict)) and rows:
                return response
            errors.append('/novel/player/video_detail/v1/ (71332 upstream): missing video_list')
        except CatalogAuthorizationStopped:
            raise
        except (requests.RequestException,ValueError,TypeError,DirectError) as exc:
            errors.append('/novel/player/video_detail/v1/ (71332 upstream): '+str(exc))
        for route, payload in attempts:
            try:
                response = self.request(base + route + '?' + query, method='POST',
                                        body=json_body(payload), headers=headers, catalog=True)
                data = response.get('data', {})
                record = data.get(series_id) if isinstance(data, dict) else None
                if not isinstance(record, dict):
                    record = data
                video = record.get('video_data') if isinstance(record, dict) else None
                rows = video.get('video_list') if isinstance(video, dict) else None
                if isinstance(rows, (list, dict)) and rows:
                    return response
                raise DirectError('响应没有有效 video_list')
            except CatalogAuthorizationStopped:
                raise
            except (requests.RequestException, ValueError, TypeError, DirectError) as exc:
                errors.append(f'{route}: {exc}')
        for label, callable_request in (
            ('/novel/player/video_detail/v1/ (standard)', lambda: self.request(
                VIDEO_DETAIL_URL, method='POST', headers=headers, catalog=True,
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
            except CatalogAuthorizationStopped:
                raise
            except (requests.RequestException, ValueError, TypeError, DirectError) as exc:
                errors.append(f'{label}: {exc}')
        try:
            return self.web_series(series_id)
        except CatalogAuthorizationStopped:
            raise
        except (requests.RequestException, ValueError, TypeError, DirectError) as exc:
            errors.append('官网 _ROUTER_DATA 详情: '+str(exc))
        raise DirectError('所有剧集目录来源均失败（不代表作品下架）：'
                          + '; '.join(errors))

    def web_series(self, series_id):
        """Read the public web detail page's ordered vid_list."""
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
                if response.status_code in (401,403,429):
                    raise CatalogAuthorizationStopped(f'上游 HTTP {response.status_code}，停止重试')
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
            except CatalogAuthorizationStopped:
                raise
            except (requests.RequestException, ValueError, TypeError, DirectError) as exc:
                last=exc
                if attempt<2:
                    time.sleep(.3*(attempt+1))
        raise DirectError('官网详情读取失败：'+str(last))

    def directory(self,series_id):
        esc=quote_plus
        url=('https://api5-normal-sinfonlineb.fqnovel.com/reading/bookapi/directory/all_items/v?'
             +f'book_type=0&item_data_list_md5=&catalog_data_md5=&book_id={esc(series_id)}'+DIRECTORY_SUFFIX)
        return self.request(url,headers={'User-Agent':DIRECTORY_APP.user_agent},
                            device_app_id=DIRECTORY_APP.pool_app_id)

    def upstream_info(self, series_id):
        """Reproduce the original novel-sound video_detail request with its device pool."""
        body=json_body({'series_id':str(series_id),'biz_param':{
            'device_level':3,'need_all_video_definition':True,
            'need_mp4_align':False,'source':5,
            'use_os_player':False,'video_id_type':1}})
        return self.request(
            UPSTREAM_DETAIL_URL,method='POST',body=body,device_app_id=DETAIL_COMPAT.pool_app_id,catalog=True,
            headers={'User-Agent':UPSTREAM_DETAIL_UA,
                     'Accept':'application/json; charset=utf-8,application/x-protobuf',
                     'Content-Type':'application/json','x-xs-from-web':'0',
                     'sdk-version':'2'})

    def info(self,series_id):
        body=json_body({'series_id':str(series_id),'biz_param':{'device_level':3,
            'need_all_video_definition':True,'need_mp4_align':False,'source':5,
            'use_os_player':False,'video_id_type':1}})
        return self.request(VIDEO_DETAIL_URL,method='POST',body=body,catalog=True,
                  headers={'User-Agent':VIDEO_DETAIL_UA,'Accept':'application/json; charset=utf-8,application/x-protobuf',
                  'Content-Type':'application/json','x-xs-from-web':'0','sdk-version':'2'})

    def _source_upstream_v5(self, video_id, *, include_bytevc2=False):
        budget=_PlaybackBudget()
        try:
            return self._source_upstream_v5_with_budget(
                video_id,budget,include_bytevc2=include_bytevc2)
        finally:
            elapsed=budget.clock()-budget.started
            print(f'[drama-direct] 取流耗时 视频={video_id}，'
                  f'排队={budget.queue_seconds:.2f}s，请求={budget.request_seconds:.2f}s，'
                  f'总计={elapsed:.2f}s，已发={budget.request_count}，'
                  f'取流预算={budget.seconds:.0f}s，排队预算={budget.queue_limit:.0f}s',
                  file=sys.stderr,flush=True)

    def _source_upstream_v5_with_budget(self, video_id, budget, *, include_bytevc2=False):
        """支持单设备遇阻自动冷却并切备用设备重试（单集最多换 1 次设备防洗池）。"""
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
        all_failures=[]
        all_devices_empty=True

        for device_attempt in range(2):
            failures=[]
            empty_routes=0
            self._playback_gate.check()
            budget.remaining()
            device=self.pool.get(app_id=PLAYBACK_V5.pool_app_id,purpose='playback')
            device_rejected=False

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
                    with self._playback_gate.turn(budget):
                        url,headers=sign_v5(base,body,device,profile='device_74532',extra_query=extra)
                        if method=='GET':
                            headers.pop('Content-Type',None)
                            headers.pop('Content-Encoding',None)
                            headers.pop('x-ss-stub',None)
                        response=_playback_http_response(
                            lambda: self._playback_gate.send(
                                lambda timeout: self._send_playback_http(
                                    method,url,headers=headers,timeout=timeout,
                                    body=body if method=='POST' else None),
                                budget,self.timeout))
                        if not response.content:
                            if response.status_code==200:
                                empty_routes+=1
                                if empty_routes==len(routes):
                                    device_rejected=True
                            sent=_playback_request_summary(response,method,body)
                            raise DirectError(_empty_playback_response_message(response,video_id)+'；'+sent)
                        all_devices_empty=False
                        self._playback_gate.note_episode(video_id,all_empty=False)
                        data=_diagnostic_json(response,'V5 '+route)
                        if not isinstance(data,dict):raise DirectError('非JSON对象')
                        code=str(data.get('code'))
                        if code in ('401','403'):
                            raise _PlaybackRequestStopped(f'取流未获授权（业务码 {code}），不再尝试')
                        if code=='429':
                            self._playback_gate.rate_limited(response.headers.get('Retry-After'), '业务码 429')
                    if data.get('success') is False or data.get('code') not in (None,0,'0',200,'200'):
                        raise DirectError(f"业务响应 code={data.get('code')}, message={str(data.get('message') or data.get('error') or '')[:140]}")
                    def fetch_fallback(fallback_url):
                        response=self._playback_gate.send(lambda timeout: requests.get(self._url(fallback_url),headers={'User-Agent':
                            'com.xs.fm/632 (Linux; U; Android 15; zh_CN; 23049RAD8C; Build/AQ3A.250226.002)'},
                            timeout=timeout),budget,self.timeout)
                        response.raise_for_status()
                        return response.json()
                    parsed=parse_v5_sources(data,str(video_id),include_bytevc2=include_bytevc2,
                                            fetch_fallback=fetch_fallback)
                    if not parsed.get('variants'):
                        raise DirectError('无兼容的视频档位')
                    self.pool.mark_verified(device['device_id'])
                    sent=_playback_request_summary(response,method,body)
                    print(f'[drama-direct] V5 取流成功: {route}, 视频={video_id}；{sent}',
                          file=sys.stderr,flush=True)
                    return parsed
                except (requests.RequestException, ValueError, DirectError) as exc:
                    reason=f'{route}: {type(exc).__name__}: {exc}'
                    failures.append(reason)
                    print('[drama-direct] '+reason,file=sys.stderr,flush=True)
                    if isinstance(exc,_PlaybackRequestStopped) or '未获授权' in str(exc):
                        if '429' not in str(exc) and '冷却' not in str(exc):
                            device_rejected=True
                        break

            all_failures.extend(failures)
            if device_rejected:
                self.pool.report_failure(device['device_id'], hard_ban=False, cooldown_sec=1800)
                if device_attempt == 0:
                    continue
            else:
                all_devices_empty=False
                break

        if all_devices_empty:
            self._playback_gate.note_episode(video_id,all_empty=True)
        raise DirectError('视频取流失败: '+'; '.join(all_failures))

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
            dev=self.pool.get(app_id='8662',purpose='playback')
            url,headers=sign_v5(base,body,dev)
            headers['x-ss-dp']='8662'
            headers['lc']='101'
            cookie=guest_cookie_header(url,dev,enabled=True)
            if cookie:
                headers['Cookie']=cookie
            try:
                response=requests.post(self._url(url),headers=headers,data=body,timeout=self.timeout)
                if response.status_code in (401,403,429):
                    raise _PlaybackRequestStopped(f'取流 HTTP {response.status_code}，停止重试')
                response.raise_for_status()
                data=_diagnostic_json(response, "V5视频取流")
                if not isinstance(data,dict):raise DirectError('V5没有返回JSON对象')
                if str(data.get('code')) in ('401','403','429'):
                    raise _PlaybackRequestStopped(f"取流业务码 {data['code']}，停止重试")
                if data.get('success') is False or data.get('code') not in (None,0,'0',200,'200'):
                    raise DirectError(str(data.get('message') or data.get('error') or data.get('code')))
                self.pool.mark_verified(dev['device_id'])
                def fetch_fallback(url):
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
            except _PlaybackRequestStopped:
                raise
            except (requests.RequestException,ValueError,DirectError) as exc:
                last=exc
                print(f'[drama-direct] 视频取流 id={video_id}, attempt={i+1}/2, '
                      f'{type(exc).__name__}: {exc}', file=sys.stderr, flush=True)
                if i==0:time.sleep(.5)
        raise DirectError(f'视频取流失败: {last}')