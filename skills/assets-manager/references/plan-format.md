# plan.yaml (폴더 요청 · AI에게 맡기기 · 내보내기)

`inbox/<요청 id>/out/plan.yaml`에 쓴다. 새 메타·규칙 파일과 스킬 폴더는 같은 `out/` 아래에 라이브러리와 같은 상대 경로로 둔다(예: `out/image/foo.meta.yaml`, `out/sets/bar.md`, `out/skills/example-skill/SKILL.md`).

```yaml
request: <요청 id>
summary: 무엇을 만들었는지 한 줄
create:                     # 새로 만든 파일
  - path: image/foo.meta.yaml
    reason: ...
  - type: skill
    path: skills/example-skill  # SKILL.md가 든 폴더 전체
    uses: <붙일 규칙 노드 id 또는 @target>
    approval: human             # 생략 가능; coordinator는 현재 적용 불가
    source: 내부 초안             # 외부라면 출처를 구체적으로 적기
    commit: <원본 고정 커밋>      # 알 때만
    license: <원본 라이선스>       # 알 때만
    source_link: <원본 참조 URL>   # 알 때만
    reason: ...
update:                     # 기존 규칙 노드의 키 추가·변경 (삭제 불가, 꼭 필요할 때만)
  - node: <기존 규칙 노드 id>     # 요청이 가리키는 노드면 @target
    set_rules:
      <키>: <텍스트 값 또는 ref:<id>>
    reason: ...
relations:                  # 참고용 연결 (프롬프트에는 안 들어감)
  - { from: <id>, type: similar_to | variant_of | pairs_with | supersedes | derived_from, to: <id>, reason: ... }
missing: []                 # 넣지 못한 원본 파일 이름
```
- 연결을 비워 두어도 앱이 놓인 노드의 하위로 자동 연결한다(새 원칙은 그 노드가 `uses`로 붙임).
- 기존 키를 바꾸는 update는 사용자가 따로 확인한다.
- 이미 등록된 파일은 새로 만들지 말고 그 id로 연결만 한다.
- 스킬의 `SKILL.md` 프런트매터에는 폴더 이름과 같은 `name`과 문자열 `description`이 필요하다. 상대 참조 파일을 모두 포함하고, 심볼릭 링크·상위 경로 이동을 넣지 않는다. 파일 하나는 5MB, 초안 폴더 전체는 20MB 이하여야 한다. 본문이 500줄을 넘으면 사람에게 경고한다. 앱이 요청 목록과 미리보기에 스킬 제안을 표시하며, 사람이 선택해 적용하면 기존 스킬 가져오기와 규칙 노드의 `uses` 연결을 실행한다. 미리보기 뒤 파일을 바꾸면 다시 미리 봐야 한다. `approval: coordinator`는 허용 기록(`이름@초안 SHA-256`) 대조 인터페이스만 예약돼 있고 적용은 차단된다.
