

<details><summary>질문: 클로드나 GPT로는 안 돌아가나?</summary>
돌아간다. 모델이 필요한 autorag search 쪽 목록(autorag models list)에 1,706개가 있고 anthropic(Claude 18개), openai(GPT 41개), qwen-token-plan, openrouter, amazon-bedrock 등이 들어 있다. --model-provider anthropic --model-id claude-sonnet-5-5 식으로 고른다. 이 PC에는 연결된 키가 없어(models list --available = 0개) 실제로 돌려 보지는 않았다.

우리 구조에서는 상관이 적다. 검색(lite)은 모델 없이 돌고, 찾은 카드를 읽는 오케스트레이터 자리는 AutoRAG 밖이라 Qwen·Claude·GPT 아무거나 넣을 수 있다. 해커톤 규칙상 "Build with Qwen"이라 발표용 실행은 Qwen이 안전하다.
</details>
