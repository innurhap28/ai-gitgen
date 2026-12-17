# CLI 명령어 처리
import argparse
from openai import AuthenticationError, APIConnectionError, RateLimitError
from .git_manager import check_git_repository, get_current_branch, get_git_status, get_staged_diff
from .safety import limit_diff, mask_secrets
from .prompt import build_commit_prompt, build_pr_prompt
from .validator import validate_commit_message, validate_pr_response
from .config import DEFAULT_MAX_TOKENS, DEFAULT_TEMP, MAX_DIFF_FILES, MAX_DIFF_LINES, OPENAI_MODEL
from .output_generator import generate_with_validation

def parse_args():
    parser = argparse.ArgumentParser(prog="ai-gitgen")
    subparsers = parser.add_subparsers(dest="command", required=True)

    commit_parser = subparsers.add_parser("commit")
    commit_parser.add_argument("--model", default=OPENAI_MODEL)
    commit_parser.add_argument("--temperature", type=float, default=DEFAULT_TEMP)
    commit_parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    commit_parser.add_argument("--safe-mode", action="store_true")

    pr_parser = subparsers.add_parser("pr")
    pr_parser.add_argument("--model", default=OPENAI_MODEL)
    pr_parser.add_argument("--temperature", type=float, default=DEFAULT_TEMP)
    pr_parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    pr_parser.add_argument("--safe-mode", action="store_true")

    return parser.parse_args()

def run_cli():
    args = parse_args()

    try:
        if args.command == "commit":
            result = run_commit(args)
            if result is not None:
                print_result(result, mode="commit")
        elif args.command == "pr":
            result = run_pr(args)
            if result is not None:
                print_result(result, mode="pr")
        return 0
    
    except AuthenticationError:
        print("오류: API 인증에 실패했습니다. API 키를 확인하세요.")
    except APIConnectionError:
        print("오류: 서버에 연결할 수 없습니다. 네트워크를 확인하세요.")
    except RateLimitError:
        print("오류: API 사용 한도에 도달했습니다. 사용량과 결제 상태를 확인하세요.")
    except (RuntimeError, ValueError) as e:
        print(f"오류: {e}")
    return 1

def prepare_prompt_diff(staged_diff, safe_mode):
    masked_diff = mask_secrets(staged_diff)
    if safe_mode:
        return limit_diff(masked_diff, max_files=MAX_DIFF_FILES, max_lines=MAX_DIFF_LINES)
    return masked_diff

def run_commit(args):
    if not check_git_repository():
        raise RuntimeError("Git 저장소가 아닙니다.")

    staged_diff = get_staged_diff()
    if not staged_diff.strip():
        if get_git_status():
            print("커밋할 변경 사항을 git add <파일>로 스테이징하세요.")
        else:
            print("커밋할 변경 사항이 없습니다.")
        return None
    status_text = get_staged_diff(name_status=True)
    changed_file_count = len(status_text.splitlines())
    print(f"[INFO] 스테이징된 변경 파일: {changed_file_count}개")
    diff_line_count = len(staged_diff.splitlines())
    print(f"[INFO] Git diff 수집 완료: {diff_line_count}줄")
    prompt_diff = prepare_prompt_diff(staged_diff, args.safe_mode)
    prompt = build_commit_prompt(status_text, prompt_diff)
    print("[INFO] AI API 요청 중...")
    result = generate_with_validation(
        prompt=prompt,
        validator=validate_commit_message,
        model=args.model,
        temperature=args.temperature,
        max_tokens=args.max_tokens,
        ask_retry=ask_retry,
    )

    return result

def run_pr(args):
    if not check_git_repository():
        raise RuntimeError("Git 저장소가 아닙니다.")

    staged_diff = get_staged_diff()
    if not staged_diff.strip():
        print("스테이징된 변경 사항이 없습니다. git add를 먼저 실행하세요.")
        return None

    branch_name = get_current_branch()
    print(f"[INFO] 현재 브랜치: {branch_name}")
    
    status_text = get_git_status()
    prompt_diff = prepare_prompt_diff(staged_diff, args.safe_mode)
    prompt = build_pr_prompt(status_text, prompt_diff)
    print("[INFO] AI API 요청 중...")
    result = generate_with_validation(
        prompt=prompt,
        validator=validate_pr_response,
        model=args.model,
        temperature=args.temperature,
        max_tokens=args.max_tokens,
        ask_retry=ask_retry,
    )

    return result

def print_result(result, mode):
    print("[DONE] 메시지 생성 완료")
    if mode == "commit":
        print("--- Commit Message ---")
        print(result)
        print("----------------------")
        print("\n위 커밋 메시지를 복사한 뒤 내용을 검토하고 적용하세요.")

    elif mode == "pr":
        print("--- PR Title ---")
        print(result["title"])
        print()
        print("--- PR Body ---")
        print(result["body"])
        print("----------------")
        print("\nAI가 생성한 초안입니다. 내용과 테스트 결과를 검토한 뒤 사용하세요.")

def ask_retry(error):
    print(f"검증 실패: {error}")
    while True:
        answer = input("추가 API 요청으로 재생성할까요? [y/n]: ").strip().lower()
        if answer == "y":
            return True
        elif answer == "n":
            return False
        else:
            print("잘못된 입력입니다. y 또는 n을 입력하세요.")