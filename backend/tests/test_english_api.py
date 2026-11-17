from fastapi.testclient import TestClient
from app.main import app
import app.api.routes as routes

client = TestClient(app)


def test_health():
    response = client.get('/api/v1/health')
    assert response.status_code == 200
    assert response.json()['status'] == 'ok'


def test_english_chat_contract(monkeypatch):
    async def fake_chat(request):
        return {
            'reply': 'What do you usually do on weekends?',
            'translation': '你周末通常做什么？',
            'correction': '',
            'helpful_phrases': ['I usually...（我通常……）'],
        }
    monkeypatch.setattr(routes, 'english_chat', fake_chat)
    response = client.post('/api/v1/english/chat', json={
        'level': 'beginner', 'mode': 'scene', 'topic': 'daily',
        'user_message': '', 'history': [], 'correction_mode': 'after',
    })
    assert response.status_code == 200
    assert response.json()['reply'].startswith('What do you')


def test_english_review_contract(monkeypatch):
    async def fake_review(request):
        return {
            'total_score': 78,
            'overall_comment': 'You answered clearly.',
            'level_observation': '适合初级练习者。',
            'dimensions': [{'name': '语法准确性', 'score': 16, 'comment': '句子基本完整。', 'evidence': 'I like coffee.'}],
            'corrections': [], 'useful_phrases': ['I usually...'],
            'strengths': ['回答切题。'], 'improvements': ['补充更多细节。'],
            'next_practice': '用三句话介绍你的周末。',
        }
    monkeypatch.setattr(routes, 'english_review', fake_review)
    response = client.post('/api/v1/english/review', json={
        'level': 'beginner', 'mode': 'free', 'topic': 'daily',
        'conversation': [
            {'role': 'assistant', 'content': 'What do you like? '},
            {'role': 'user', 'content': 'I like coffee.'},
        ],
    })
    assert response.status_code == 200
    assert response.json()['total_score'] == 78


def test_english_chat_rejects_unknown_level():
    response = client.post('/api/v1/english/chat', json={
        'level': 'expert', 'mode': 'scene', 'topic': 'daily', 'user_message': 'Hello',
    })
    assert response.status_code == 422


def test_tts_contract(monkeypatch):
    monkeypatch.setattr(routes, 'synthesize_english_audio', lambda text, level: 'bXAzZGF0YQ==')
    response = client.post('/api/v1/speech/synthesize-english', json={
        'text': 'How are you?', 'level': 'beginner',
    })
    assert response.status_code == 200
    assert response.json()['codec'] == 'mp3'
    assert response.json()['audio_base64'] == 'bXAzZGF0YQ=='
