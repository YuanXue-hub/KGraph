"""在线模型接口与轻量向量缓存。没有本地模型。"""
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import numpy as np


class Provider:
    def __init__(self, cache: Path):
        self.cache = cache
        self.settings_path = cache.parent / 'model-settings.json'
        self.base_url = os.getenv('MODEL_BASE_URL', 'https://openrouter.ai/api/v1').rstrip('/')
        self.chat_model = os.getenv('CHAT_MODEL', 'openai/gpt-4.1-mini')
        self.embedding_model = os.getenv('EMBEDDING_MODEL', 'openai/text-embedding-3-small')
        self._api_key = os.getenv('OPENROUTER_API_KEY', '')
        if self.settings_path.exists():
            saved = json.loads(self.settings_path.read_text())
            self.base_url = saved['base_url']
            self.chat_model = saved['chat_model']
            self.embedding_model = saved['embedding_model']

    @property
    def enabled(self):
        return bool(self._api_key)

    def settings(self):
        return {'base_url': self.base_url, 'chat_model': self.chat_model, 'embedding_model': self.embedding_model,
                'api_key_configured': self.enabled, 'embedding_dimensions': 512}

    def configure(self, base_url, chat_model, embedding_model, api_key=None, clear_api_key=False):
        base_url = base_url.strip().rstrip('/')
        url = urlsplit(base_url)
        if url.scheme not in ('http', 'https') or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError('请填写完整的模型接口地址，不要在地址中携带 Key、用户名或查询参数。')
        chat_model, embedding_model = chat_model.strip(), embedding_model.strip()
        if not chat_model or not embedding_model:
            raise ValueError('请填写问答模型和向量模型名称。')
        saved = {'base_url': base_url, 'chat_model': chat_model, 'embedding_model': embedding_model}
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings_path.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding='utf-8')
        self.base_url, self.chat_model, self.embedding_model = base_url, chat_model, embedding_model
        if clear_api_key:
            self._api_key = ''
        elif api_key and api_key.strip():
            self._api_key = api_key.strip()
        return self.settings()

    def request(self, endpoint, payload):
        key = self._api_key
        if not key:
            raise ValueError('尚未配置模型 API Key，请到“模型设置”填写；结构化查询与关系遍历仍可使用。')
        try:
            with httpx.Client(timeout=120) as client:
                response = client.post(self.base_url + '/' + endpoint,
                                       headers={'Authorization': 'Bearer ' + key}, json=payload)
        except httpx.HTTPError as error:
            raise RuntimeError('无法连接模型接口，请检查地址和网络。') from error
        if response.status_code != 200:
            raise RuntimeError(f'模型接口返回 HTTP {response.status_code}，请检查 Key、模型名称与服务额度。')
        data = response.json()
        if 'error' in data:
            raise RuntimeError('模型接口返回错误，本次调用未完成。')
        return data

    def vectors(self, texts):
        identity = json.dumps([self.base_url, self.embedding_model, 512, texts], ensure_ascii=False)
        key = hashlib.sha256(identity.encode()).hexdigest()
        file = self.cache / (key + '.npy')
        if file.exists():
            return np.load(file, allow_pickle=False), True
        data = self.request('embeddings', {'model': self.embedding_model, 'input': texts, 'dimensions': 512})
        vectors = np.asarray([d['embedding'] for d in sorted(data['data'], key=lambda x: x['index'])], dtype=np.float32)
        vectors /= np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)
        self.cache.mkdir(parents=True, exist_ok=True)
        np.save(file, vectors, allow_pickle=False)
        return vectors, False

    def chat(self, messages, tools):
        return self.request('chat/completions', {'model': self.chat_model, 'messages': messages,
                            'tools': tools, 'tool_choice': 'auto', 'temperature': 0.1})['choices'][0]['message']

    def check_connection(self):
        results = {}
        for kind in ('chat', 'embedding'):
            try:
                if kind == 'chat':
                    response = self.request('chat/completions', {'model': self.chat_model,
                        'messages': [{'role': 'user', 'content': 'Reply with OK.'}], 'max_tokens': 8})
                    if not response.get('choices'):
                        raise ValueError('问答接口没有返回 choices。')
                    results[kind] = {'ok': True, 'message': '问答模型已返回响应'}
                else:
                    response = self.request('embeddings', {'model': self.embedding_model, 'input': ['连接检查'], 'dimensions': 512})
                    dimensions = len(response.get('data', [{}])[0].get('embedding', []))
                    if dimensions != 512:
                        raise ValueError(f'接口返回 {dimensions} 维，当前检索需要 512 维。')
                    results[kind] = {'ok': True, 'message': '向量模型已返回 512 维向量'}
            except Exception as error:
                results[kind] = {'ok': False, 'message': str(error) if isinstance(error, (ValueError, RuntimeError)) else '模型响应格式不符合当前接口要求。'}
        return results
