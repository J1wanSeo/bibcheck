# bibcheck

BibTeX 참고문헌을 여러 공식 기록과 필드별로 대조하는 검사 도구입니다. 출처가 모두 일치할 때만 수정안을 내고, 출처끼리 갈리면 원래 값을 두고 각 출처의 값과 링크를 보여 줍니다.

## 필요한 것

- Python 3.10 이상. 추가 패키지는 없습니다.
- 인터넷 연결 (Crossref, DBLP 공개 질의 서비스, arXiv, ePrint, OpenAlex, CVF).
- `--edu` 단계를 쓸 때만: ChatGPT Edu 계정으로 로그인한 [Codex CLI](https://github.com/openai/codex). 없으면 그 단계만 건너뜁니다.

## 실행

이 저장소를 받은 폴더(이 파일이 있는 곳)에서 실행합니다.

```
python3 -m bibcheck 논문.bib --out 결과폴더
python3 -m bibcheck 논문.bib --out 결과폴더 --edu --as-of 2026-09-25
python3 -m bibcheck 논문.tex --keys hnsw,frozen      # .tex 안의 filecontents 도 읽음
```

| 옵션 | 뜻 |
|---|---|
| `--out 폴더` | 결과를 쓸 폴더 (기본 `bibcheck-out`) |
| `--edu` | DB가 판정하지 못한 논문을 ChatGPT Edu가 웹에서 찾음. 답은 코드가 검증하고, 파일에는 반영하지 않음 |
| `--as-of 날짜` | 논문 제출일. 그 뒤의 해에 나온 출판본은 "당시에는 맞았음"으로 표시 |
| `--keys a,b` | 일부 항목만 검사 |
| `--cache 폴더` | 조회 결과 저장 위치. 다시 실행하면 저장된 것을 씀 |
| `--offline --records 파일` | 네트워크 없이 저장된 기록으로만 판정 |

처음 실행할 때 참고문헌 100여 개에 몇 분이 걸립니다. 다시 실행하면 저장된 조회 결과를 써서 빨라집니다.

## 결과

- `report.html`: 브라우저로 여는 리포트. 현재값(붉은 취소선)과 제안값(초록)을 나란히 보여 주고, 출처마다 그 출처가 말한 값과 링크가 붙습니다. 위의 단추로 상태별로 걸러 봅니다.
- `report.md`: 같은 내용의 글자판.
- `fixed.bib`: 출처가 일치한 수정(`fix`, `add`)만 반영한 파일. 그 밖의 글자는 원본과 같습니다. **원본을 덮어쓰지 않으므로, 리포트를 읽고 받아들일 것만 옮기세요.**
- `records.json`: 출처에서 받은 기록 원본.

| 상태 | 뜻 | 할 일 |
|---|---|---|
| `changes` | 출처가 일치하는 수정·추가 제안이 있음 | 리포트의 링크를 확인하고 반영 |
| `held` | 출처끼리 값이 다름 | 링크를 열어 어느 쪽이 맞는지 직접 판단 |
| `published` | preprint로 인용했는데 출판본이 있음 | 출판본으로 바꿀지 결정 |
| `published_later` | 출판본이 `--as-of` 날짜보다 늦은 해에 나옴 | 최종본에서 바꿀지 결정 |
| `accepted` | preprint 페이지에 "채택됨"만 있고 출판 기록은 없음 | 나중에 다시 확인 |
| `search` | DB에는 없고 Edu 검색으로만 찾음 | 링크를 열어 확인. 자동 반영 안 됨 |
| `unresolved` | 어느 출처에서도 판정하지 못함 | 직접 확인 |
| `unchecked` | 조회에 실패한 출처가 있음 | 다시 실행 |
| `ok` / `skipped` | 차이 없음 / 웹페이지·책 등 대상 아님 | – |

## 밖으로 나가는 정보

- 공식 DB에는 인용한 논문의 제목·DOI·arXiv 번호만 보냅니다.
- `--edu`는 인용한 논문의 제목·저자·연도·학회만 ChatGPT Edu에 보냅니다. 작성 중인 논문의 본문은 보내지 않습니다.
- 인용 목록 자체가 연구 방향을 드러낼 수 있습니다. 공개 전인 원고에 `--edu`를 쓸지는 직접 판단하세요.
- Edu가 답한 URL은 공인 주소일 때만 열어 봅니다.

## 알려진 한계

- 연도는 연 단위로만 비교합니다. `--as-of`와 같은 해에 나온 출판본은 "월 확인 필요"로 남습니다.
- 한 출처만 값을 준 필드는 그 출처만으로 수정안이 나옵니다. 리포트의 출처 칸에서 몇 곳이 말했는지 확인하세요.
- Edu 검색 검증은 "그 페이지에 그 문장과 제목이 있는가"까지만 봅니다. 그 문장이 출판을 뜻하는지, 공식 사이트인지는 사람이 봐야 합니다.
- 학회 약칭 대응표는 컴퓨터 분야 주요 학회 28개뿐입니다.
- DBLP는 컴퓨터 분야만 다룹니다. 다른 분야는 사실상 Crossref 한 곳에 의존합니다.

## 시험

```
python3 -m unittest discover -s bibcheck/tests -t .
```

## 예제

`example/sample.bib`는 Google Scholar가 내보낸 그대로의 BibTeX 6개(공개 논문)입니다. `example/out/`에 실행 결과가 들어 있습니다.

```
python3 -m bibcheck bibcheck/example/sample.bib --out 내결과                 # 직접 조회
python3 -m bibcheck bibcheck/example/sample.bib --out 내결과 --offline \
        --records bibcheck/example/out/records.json                           # 저장된 기록으로 재현
```

6개 중 2개는 출판됐는데 preprint로 나오고, 2개는 연도가 온라인 선공개 연도이며, 1개는 저자가 `and others`로 잘려 있습니다.

## 만든 방법과 라이선스

- 코드는 AI 코딩 도구(Claude Code)의 도움을 받아 작성했습니다. `--edu` 단계는 ChatGPT Edu 계정의 Codex CLI를 씁니다.
- MIT 라이선스입니다 (`LICENSE`).
