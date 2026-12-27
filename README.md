# WIDN Math · AI Math Coach

중학교 2학년 1학기 수학 문제를 풀면 **유형별 약점**을 찾아 보완 문제를 추천하고, 막히는 문제는 **풀이 챗봇**이 함께 풀어주는 학습 서비스입니다.

> SSAFY 15기 1학기 프로젝트 · 2026.05 – 2026.06 · 2인 팀

<br>

## 주요 기능

- **퀴즈 풀기** — 대단원·중단원·문항 수를 골라 출제, 수식은 KaTeX로 렌더링
- **약점 분석** — 채점 후 유형별 오답률을 계산해 취약 유형 Top 3와 AI 코칭 피드백 제공
- **보완 문제 추천** — 취약 유형마다 같은 유형의 비슷한 문제를 `하` 2문제 + `중` 1문제로 추천 (pgvector 유사도 검색)
- **도전 문제** — 전부 맞히면 같은 단원에서 한 단계 어려운 문제 추천
- **복습과 마스터 기록** — 오답 이어풀기, 유형별 복습 전후 정답률 기록
- **풀이 챗봇** — 문제별 질문에 답하되, 수학과 무관하거나 악성인 질문과 지나치게 길어진 대화는 차단
- **커뮤니티 · 대시보드** — 문제별 토론 게시판, 학습 히스토리와 연속 학습일

<br>

## AI 코칭 흐름

퀴즈를 제출하면 LangGraph로 구성한 코칭 그래프가 결과에 따라 분기합니다.

```mermaid
flowchart LR
    S[퀴즈 제출] --> A[analyze<br/>유형별 오답률 Top 3]
    A -->|전부 정답| H[harder<br/>상위 난이도 도전 문제]
    A -->|오답 있음| F[feedback<br/>LLM 코칭 피드백]
    F --> R[rag<br/>같은 유형 유사 문제 추천]
```

- 추천 문제는 **반드시 같은 유형 안에서만** 고릅니다. 원하는 난이도가 부족하면 같은 유형의 다른 난이도로 채우고, 다른 유형 문제로는 채우지 않습니다.
- 이미 푼 문제와 앞 단계에서 추천한 문제는 제외합니다.

풀이 챗봇은 질문을 LLM에 넘기기 전에 먼저 걸러냅니다.

```mermaid
flowchart LR
    Q[학생 질문] --> V{validate}
    V -->|누적 대화 2,000자 초과| B[차단 안내]
    V -->|수학 무관 · 악성 입력| B
    V -->|통과| L[llm_chat]
    L -->|답변이 너무 짧음| RT[retry_chat]
```

- 대화 길이 초과는 API를 호출하지 않고 바로 차단합니다.
- 가드레일 판단은 JSON(`block`, `reason`)으로만 받아 분기에 사용합니다.

<br>

## 데이터

| 항목 | 내용 |
|---|---|
| 범위 | 중학교 2학년 1학기 수학 · 1,770문항 (객관식 1,463 · 주관식 307) |
| 분류 | 대단원 3개 · 유형 64개 · 난이도 상/중/하 |
| 정제 | 단원·유형 분류, 객관식 보기 복구, 정답 형식 정규화, 문제 이미지 영역 분리 |
| 출처 | [AI-Hub](https://www.aihub.or.kr) 수학 교과 문제 데이터에서 중2 1학기 범위만 추려 사용 |

정제 과정은 Django 관리 명령(`import_problems`, `normalize_quiz_answers`, `dedupe_problem_assets` 등)과 [`apply_data_recovery.sh`](apply_data_recovery.sh)로 재현할 수 있습니다.

<br>

## 기술 스택

| 분야 | 기술 |
|---|---|
| Backend | Python · Django 4.2 · Django REST Framework · PostgreSQL(Supabase), 개발용 SQLite |
| AI | LangGraph · OpenAI API (답변·코칭 `gpt-6-luna`, 질문 필터·답변 검사 `gpt-5.4-mini`, `text-embedding-3-small`) · pgvector |
| Frontend | Vue 3 · Pinia · Vue Router · Vite · KaTeX |

<br>

## 역할

| 이름 | 담당 |
|---|---|
| 송수빈 ([suvinn](https://github.com/suvinn)) | 백엔드 · 데이터 · AI — 데이터 정제와 유형 분류, DB 설계, REST API, LangGraph 코칭·챗봇 파이프라인, RAG 추천 |
| 조유진 ([olaflove](https://github.com/olaflove)) | 프론트엔드 — Vue 화면 설계와 구현, UI 개선 |

<br>

## 실행 방법

```bash
# 1. 백엔드
pip install -r requirements.txt
# 프로젝트 루트에 .env 작성: SECRET_KEY, OPENAI_KEY
cd app
python manage.py migrate
python manage.py import_new_problems <문제 폴더>/1-01/problems.json <문제 폴더>/1-02/problems.json
python manage.py build_vector_db      # 새 문제와 바뀐 문제만 임베딩 → DB (--check: 개수만 보기)
python manage.py runserver            # http://localhost:8000

# 챗봇을 바꾼 뒤 같은 질문으로 비교 (실제 OpenAI 호출, 결과는 evals/results/)
python manage.py eval_chat <이름>               # 한 단원만: --unit 1-02

# 2. 프론트엔드
cd front
npm install
npm run dev
```

- `.env`의 `OPENAI_KEY`에는 OpenAI 공식 API 키를 넣습니다. `app/.env`가 있으면 그 파일을 먼저 읽습니다.
- 프론트엔드는 기본으로 Vite 프록시(`/api` → `localhost:8000`)를 씁니다. API 주소를 바꾸려면 `front/.env.local`에 `VITE_API_BASE_URL`을 적습니다.
- 문제 이미지(`media/`)는 레포에 포함되어 있지 않습니다.
- `DATABASE_URL`이 없으면 SQLite(`app/db.sqlite3`)를 씁니다. 벡터 거리는 Postgres에서만 재므로, SQLite에서는 유형과 난이도만 맞춰 추천합니다.
- `scripts/`와 `src/`의 데이터 정제 코드를 쓰려면 `scripts/requirements.txt`도 설치합니다.

### 서버에 올리기

[`vercel.json`](vercel.json)이 화면(`front/`)과 서버(`app/`)를 한 Vercel 프로젝트에 올립니다. `/api`, `/admin`, `/static`은 Django가, 나머지는 Vue 화면이 받습니다. DB는 Supabase(Postgres)를 씁니다.

| 환경 변수 | 뜻 |
|---|---|
| `SECRET_KEY`, `OPENAI_KEY` | 반드시 넣습니다. |
| `DATABASE_URL` | Supabase의 Postgres 주소. Vercel에는 transaction mode(6543번 포트) 주소를 넣습니다. |
| `SIGNUP_CODE` | 이 코드를 아는 사람만 가입합니다. 비워 두면 가입이 막힙니다. |
| `DAILY_CHAT_LIMIT` | 학생 한 명의 하루 챗봇 질문 수. 기본 30개입니다. |
| `ALLOWED_HOSTS` | 직접 산 도메인을 쓸 때만 넣습니다. Vercel이 준 주소는 자동으로 채워집니다. |

DB는 처음 한 번, 그리고 모델이 바뀔 때 맥에서 준비합니다. 이때는 session mode(5432번 포트) 주소를 `DATABASE_URL`로 씁니다.

```bash
python manage.py migrate
python manage.py createcachetable     # 처음 한 번. 로그인 시도 횟수를 세는 표
python manage.py createsuperuser      # 처음 한 번. 관리자 계정
```

Supabase의 Data API는 쓰지 않으므로 끕니다. 테스트를 Postgres로 돌릴 때는 `DJANGO_DEBUG=true`를 함께 넣습니다.

관리자 계정으로 `/admin/`에 들어가면 학생별 오늘 질문 수와 이번 달 예상 비용을 보고, 하루 질문 수를 학생마다 바꿀 수 있습니다.
