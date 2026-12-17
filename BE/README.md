# Tech Blog Aggregator Backend

FastAPI와 PostgreSQL 기반 기술 블로그 서비스의 백엔드(API·검색·DB)입니다.

서버를 실행한 뒤 `http://127.0.0.1:5000/api/docs`에서 Swagger UI로 모든 API를 바로 호출해 볼 수 있습니다.

## 담당 범위

| 담당 | 범위 | 이 폴더에 있는가 |
| --- | --- | --- |
| 2번 백엔드 | FastAPI, API, 검색, DB 구조·연결(수집 결과 가져오기 포함), 회원, 키워드 구독 API | 있음 |
| 3번 RSS 수집 | RSS 자동 수집, 파싱, 중복 제거, JSON 저장 | 없음 (`rss-collector/`, 3번이 작성) |
| 4번 알림·배포 | Discord 알림 발송, 스케줄링, Docker | 없음 (4번이 작성) |

## 데이터 구조

- `blogs`: 블로그·회사·RSS 주소, 활성 상태, 수집 상태 컬럼(`etag`, `last_modified`, `last_checked_at`, `last_success_at`, `last_error`)
- `articles`: 블로그별 글 식별자(`entry_key`), 제목, 원문 주소, 작성자, 요약·본문, 게시·수집 시각
- 검색 색인: `articles`의 제목·요약·본문·작성자 컬럼에 건 pg_trgm GIN 색인. 원본 컬럼에 바로 걸려 있어서 글을 넣거나 고치면 자동으로 맞춰짐
- `users`, `auth_tokens`, `auth_action_tokens`, `login_attempts`: 회원·로그인
- `subscriptions`: 사용자별 키워드 구독과 Discord 웹훅 주소

테이블은 서버를 띄우거나 `python -m app.cli`를 실행할 때 `app/db.py`의 마이그레이션으로 만들어집니다.
날짜·시각 컬럼은 SQLite 시절 API 응답 형식을 그대로 지키려고 TEXT(`COLLATE "C"`)로 저장합니다.

## RSS 수집 결과를 DB에 넣기 (3번 → 2번)

3번의 수집기(`rss-collector/`)는 결과를 JSON 파일로 저장하고, 백엔드가 그 파일을 DB로 가져옵니다.

```powershell
.venv\Scripts\python.exe -m app.cli import-rss ..\rss-collector\blogs.json ..\rss-collector\posts.json
```

- **블로그:** `blogs.json`의 `rss_url`을 기준으로 등록·갱신합니다. `enabled: false`이면 비활성으로 들어가 목록과 검색에서 빠집니다.
- **글:** `posts.json`의 `link`를 중복 기준으로 씁니다. 여러 번 실행해도 같은 글이 두 번 들어가지 않고, 이미 있는 글은 제목·날짜가 갱신됩니다.
- **날짜:** ISO 8601이든 RSS 형식(`Wed, 30 Sep 2026 12:00:11 GMT`)이든 `2026-09-30T12:00:11+00:00` 형식의 UTC로 바꿔 저장합니다.
- **검색 색인:** 컬럼에 바로 걸린 색인이라 따로 할 일이 없습니다.

`app/rss_import.py`가 읽는 필드는 아래와 같습니다. `?`는 있으면 쓰는 선택 필드입니다.

| 파일 | 필드 | 들어가는 곳 |
| --- | --- | --- |
| `blogs.json` | `name`, `rss_url`, `enabled?` | `blogs.name`, `feed_url`, `active` |
| `blogs.json` | `company?`, `site_url?` | 없으면 각각 블로그 이름, RSS 주소의 도메인 |
| `posts.json` | `title`, `link`, `published`, `blog` | `articles.title`, `url`·`entry_key`, `published_at`, 블로그 연결 |
| `posts.json` | `summary?`, `content?`, `author?` | 검색 대상. 비어 있으면 제목만 검색됨 |

`posts.json`의 `blog` 값은 `blogs.json`의 `name`과 같아야 합니다. 다르면 그 글은 건너뛰고 블로그 이름을 출력합니다.

## 4번(알림·배포)과 맞물리는 지점

- **구독 정보:** `subscriptions`에서 `active = 1`이고 `discord_webhook_url`이 있는 행이 알림 대상입니다. `keyword`는 대소문자를 구분하지 않습니다.
- **알림 시점:** 4번의 스케줄러가 "3번 수집기 실행 → `import-rss` 실행 → 새 글 알림" 순서로 묶으면 됩니다. 새 글은 `articles.id`나 `created_at`이 지난번보다 큰 행으로 찾을 수 있습니다.
- **발송 기록 테이블:** `app/db.py`의 `MIGRATIONS`에 2번부터 추가합니다.
- **서버 실행(Docker용):**
  - 실행 명령은 `uvicorn run:app --host 0.0.0.0 --port 5000`입니다.
  - 상태 확인은 `GET /api/health`로 합니다.
  - DB 백업·복원은 Neon의 복원 기능(브랜치·시점 복원)으로 합니다.
  - 지금 Render 배포는 임시 `BE/Dockerfile`로 돌고 있습니다. 빌드 컨텍스트는 저장소 루트이고, 서버가 켜질 때 `import-rss`를 먼저 실행합니다. 4번이 자기 Docker·배포 설정을 만들면 바꿔도 됩니다.

## 환경변수

- `APP_ENV`: `development`, `testing`, `production`
- `SECRET_KEY`: 애플리케이션 비밀키. 운영 환경에서는 안전한 무작위 값 필수
- `DATABASE_URL`: PostgreSQL 접속 주소. 기본값은 로컬 `postgresql://techblog:techblog@localhost:5432/techblog`이고, 운영(`APP_ENV=production`)에서는 반드시 설정해야 함
- `ADMIN_API_KEY`: 관리자 API의 `X-API-Key` 값
- `CORS_ORIGINS`: 허용할 프론트엔드 Origin. 여러 개면 쉼표로 구분
- 이메일 발송: `PUBLIC_BASE_URL`, `MAIL_FROM`, `SMTP_*`, `REQUIRE_EMAIL_VERIFICATION`

## API

### 배포 CORS 확인

배포 서비스 환경변수에 `CORS_ORIGINS=https://minty-developer.github.io`를 설정하고
앱을 재시작/재배포합니다. 여러 Origin은 쉼표로 구분합니다. 앞뒤 공백과 끝 `/`는
제거하며, 경로(`/저장소명`), 쿼리, 인증정보가 포함된 URL은 설정 오류로 처리합니다.
로컬 개발용 `http://localhost:3000`도 필요하면 목록에 추가합니다.

`run.py`는 `.env`를 읽되 이미 설정된 프로세스 환경변수를 덮어쓰지 않습니다.
Docker 이미지에는 `.env`를 복사하지 않으므로 배포 서비스에서 환경변수를 주입해야 합니다.
환경변수를 바꿔도 이미 실행 중인 앱에는 반영되지 않습니다.

시작 로그 `cors_configured`의 `cors_origins`에 프론트 주소가 들어 있는지 확인합니다
(`LOG_LEVEL=INFO`). 비밀키나 전체 환경변수는 기록하지 않습니다.
아래 `BACKEND_URL`을 실제 API 서버 주소로 바꿔 실행합니다.

```sh
curl -i 'BACKEND_URL/api/articles' -H 'Origin: https://minty-developer.github.io' -H 'X-Request-ID: cors-check'
curl -i -X OPTIONS 'BACKEND_URL/api/articles' -H 'Origin: https://minty-developer.github.io' -H 'Access-Control-Request-Method: GET'
curl -i 'BACKEND_URL/api/articles' -H 'Origin: https://untrusted.example'
```

앞의 두 응답에는 `Access-Control-Allow-Origin: https://minty-developer.github.io`가,
마지막 응답에는 해당 헤더가 없어야 합니다. 일반 GET의 `request_completed` 로그에서
`request_id=cors-check`, `cors_origin_allowed=true`와 시작 로그의 `process_id`를 대조합니다.
프리플라이트는 CORS 미들웨어에서 바로 처리하므로 이 요청 로그에는 남지 않습니다.
GET 요청 로그가 없다면 요청이 이 앱에 도달했는지 배포 대상·프록시를 확인하고,
허용 판정이 true인데 외부 응답에 헤더가 없다면 프록시/캐시의 응답도 확인합니다.

- `GET /`: 서비스 안내
- `GET /api/health`: 서버 및 데이터베이스 상태
- `GET /api/docs`: Swagger UI (Authorize 버튼으로 Bearer 토큰·관리자 키 입력)
- `GET /api/redoc`: ReDoc 문서
- `GET /api/openapi.json`: OpenAPI 3.1 명세 (FastAPI가 자동 생성)
- `GET /api/articles`: 게시글 목록 및 검색
- `GET /api/articles/{article_id}`: 게시글 상세 조회
- `GET /api/blogs`: 활성 기술 블로그 목록
- `GET /api/blogs/{blog_id}`: 기술 블로그 상세 조회
- `POST /api/auth/register`: 회원가입
- `POST /api/auth/login`: 로그인 및 Bearer 토큰 발급
- `GET /api/auth/me`: 로그인 사용자 조회
- `PATCH /api/auth/me`: 표시 이름 수정
- `PUT /api/auth/password`: 비밀번호 변경 및 기존 토큰 폐기
- `DELETE /api/auth/me`: 회원 탈퇴
- `POST /api/auth/logout`: 현재 토큰 폐기
- `POST /api/auth/email/verification/request`: 이메일 인증 메일 재요청
- `POST /api/auth/email/verification/confirm`: 이메일 인증 확정
- `POST /api/auth/password/reset/request`: 비밀번호 재설정 메일 요청
- `POST /api/auth/password/reset/confirm`: 비밀번호 재설정 확정
- `GET /api/subscriptions`: 내 키워드 구독 목록
- `POST /api/subscriptions`: 키워드 구독 추가
- `PATCH /api/subscriptions/{subscription_id}`: Discord 웹훅 주소 및 활성 상태 변경
- `DELETE /api/subscriptions/{subscription_id}`: 키워드 구독 삭제
- `GET /api/admin/blogs`: 전체 블로그 관리 목록
- `POST /api/admin/blogs`: 블로그 등록
- `PATCH /api/admin/blogs/{blog_id}`: 블로그 수정·재활성화
- `DELETE /api/admin/blogs/{blog_id}`: 블로그 비활성화
- `GET /api/admin/status`: DB·수집 상태

## 검색

`GET /api/articles` 쿼리 파라미터:

| 파라미터 | 설명 |
| --- | --- |
| `q` | 검색어(최대 200자). 공백으로 나눈 **모든 단어**가 제목·요약·본문·작성자 중 하나에 포함된 글 |
| `blog_id` | 블로그 ID |
| `company` | 회사명(정확히 일치, 예: `카카오`) |
| `from`, `to` | 게시일 범위 `YYYY-MM-DD` |
| `sort` | `latest`(기본, 최신순) 또는 `relevance`(검색 관련도순) |
| `limit`, `offset` | 페이지네이션 (`limit` 1~100, 기본 20) |

- 단어마다 제목·요약·본문·작성자에서 대소문자 구분 없이(`ILIKE`) 부분 문자열을 찾습니다.
- pg_trgm 색인이 3글자 이상 단어를 빠르게 찾아 줍니다. `AI`, `검색` 같은 1~2글자 단어도 같은 조건으로 찾으므로 결과에서 빠지지 않습니다.
- 관련도는 단어가 들어 있는 곳의 가중치 합입니다(제목 10, 요약 3, 작성자 2, 본문 1). 점수가 같으면 최신순입니다.
- `%`, `_`, `"`, `AND` 같은 문자는 검색 문법이 아닌 일반 글자로 처리합니다. 검색어는 모두 `%s` 자리표시자로 DB에 넘깁니다.

검증 실패는 `400 {"ok": false, "error": "<안내 메시지>"}` 형식으로 응답합니다.

## 키워드 구독

- 구독을 만들 때 `discord_webhook_url`을 함께 보낼 수 있습니다. Discord 웹훅 주소 형식만 허용합니다.
  - 실제 알림 발송은 4번 담당 기능입니다.
- 웹훅을 추가하거나 바꿀 때는 `PATCH` 본문에 `discord_webhook_url`을 보냅니다. `null`을 보내면 알림이 꺼집니다.
- 구독을 일시정지하거나 다시 켤 때는 `active: false` 또는 `active: true`를 보냅니다. 두 필드는 한 요청에서 함께 바꿀 수 있습니다.

## 실행과 테스트

로컬 PostgreSQL과 백엔드는 Docker로 띄웁니다(`BE/compose.yaml`). 저장소 루트에서 실행합니다.

```powershell
docker compose -f BE/compose.yaml up -d --build    # PostgreSQL + 서버(http://localhost:5000)
docker compose -f BE/compose.yaml run --rm backend python -m unittest discover -s tests -v
docker compose -f BE/compose.yaml down              # 끄기 (데이터는 볼륨에 남음)
```

- 5000번 포트를 다른 프로그램이 쓰고 있으면 `BACKEND_PORT=5001`처럼 바꿔서 띄웁니다.
- 테스트는 테스트마다 PostgreSQL에 새 스키마를 만들고 끝나면 지웁니다. 접속할 DB는 `TEST_DATABASE_URL`로 바꿀 수 있습니다.
- Windows에서 `.venv`로 직접 실행해도 되지만, Smart App Control이 켜진 PC에서는 `psycopg`의 DLL이 막혀서 Docker로 실행해야 합니다.

### 운영 DB (Neon)

1. Neon에서 프로젝트를 만들고 접속 주소(`postgresql://...?sslmode=require`)를 복사합니다.
2. Render 서비스 환경변수에 `DATABASE_URL`로 넣고 재배포합니다. 서버가 켜질 때 테이블을 만들고 `import-rss`로 글을 채웁니다.
3. 회원·구독 데이터는 이제 Neon에 남아서 재배포해도 사라지지 않습니다.

## 운영 명령

```powershell
docker compose -f BE/compose.yaml run --rm backend python -m app.cli prune-auth-tokens
docker compose -f BE/compose.yaml run --rm backend python -m app.cli prune-login-attempts
```

DB 백업·복원은 Neon 대시보드의 복원 기능을 씁니다(예전 SQLite 파일 백업 명령은 없앴습니다).

이메일 인증과 비밀번호 재설정 메일을 실제로 보내려면 `SMTP_HOST`, `SMTP_PORT`, `MAIL_FROM`을 설정합니다. 이메일 인증을 로그인 필수 조건으로 만들려면 `REQUIRE_EMAIL_VERIFICATION=true`를 씁니다.
