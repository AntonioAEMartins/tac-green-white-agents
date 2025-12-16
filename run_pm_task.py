#!/usr/bin/env python3
"""
PM Task Runner - Main orchestrator for running PM tasks from TheAgentCompany benchmark.

This script discovers and runs individual PM task handlers from the pm_tasks/tasks/ directory.

Usage:
    python run_pm_task.py --list                    # List available tasks
    python run_pm_task.py --task pm-send-hello-message
    python run_pm_task.py --task pm-create-plane-issue --mode direct
    python run_pm_task.py --all --report            # Run all with reports
    python run_pm_task.py --task pm-assign-issues --report
"""

import argparse
import sys
from pathlib import Path
from typing import Dict, List, Type

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent))

from pm_tasks import (
    PMTaskRunner,
    RunContext,
    discover_tasks,
    save_report,
)


def list_available_tasks(handlers: Dict[str, Type[PMTaskRunner]]) -> None:
    """List all available PM task handlers."""
    print("\nAvailable PM Tasks:")
    print("=" * 60)
    
    if not handlers:
        print("  No task handlers found.")
        print("\n  Task handlers should be in: pm_tasks/tasks/")
        print("  Each handler file should start with 'pm_' prefix.")
        return
    
    # Group tasks by dependency type
    rocketchat_only = []
    plane_only = []
    gitlab_only = []
    multi_service = []
    
    for task_name, handler_class in sorted(handlers.items()):
        deps = handler_class.DEPENDENCIES
        num_deps = len(deps)
        
        if num_deps == 1:
            if "rocketchat" in deps:
                rocketchat_only.append((task_name, handler_class))
            elif "plane" in deps:
                plane_only.append((task_name, handler_class))
            elif "gitlab" in deps:
                gitlab_only.append((task_name, handler_class))
            else:
                multi_service.append((task_name, handler_class))
        else:
            multi_service.append((task_name, handler_class))
    
    def print_group(title: str, tasks: List[tuple]) -> None:
        if not tasks:
            return
        print(f"\n{title}:")
        print("-" * 50)
        for task_name, handler_class in tasks:
            deps = ", ".join(handler_class.DEPENDENCIES) if handler_class.DEPENDENCIES else "none"
            checkpoints = len(handler_class.CHECKPOINTS)
            print(f"  {task_name:<45} [{checkpoints} checkpoints]")
    
    print_group("RocketChat Tasks", rocketchat_only)
    print_group("Plane Tasks", plane_only)
    print_group("GitLab Tasks", gitlab_only)
    print_group("Multi-Service Tasks", multi_service)
    
    print()
    print(f"Total: {len(handlers)} tasks available")
    print()


def run_task(
    task_name: str,
    handlers: Dict[str, Type[PMTaskRunner]],
    mode: str = "full",
    generate_report: bool = False
) -> RunContext:
    """Run a single task."""
    if task_name not in handlers:
        print(f"Error: Task '{task_name}' not found.")
        print(f"\nAvailable tasks: {', '.join(sorted(handlers.keys()))}")
        sys.exit(1)
    
    handler_class = handlers[task_name]
    handler = handler_class()
    
    ctx = handler.run(mode=mode, generate_report=generate_report)
    return ctx


def run_all_tasks(
    handlers: Dict[str, Type[PMTaskRunner]],
    mode: str = "full",
    generate_report: bool = False
) -> List[RunContext]:
    """Run all available tasks."""
    results = []
    
    print("\n" + "=" * 60)
    print("Running All PM Tasks")
    print("=" * 60)
    
    for i, task_name in enumerate(sorted(handlers.keys()), 1):
        print(f"\n[{i}/{len(handlers)}] Running: {task_name}")
        print("-" * 40)
        
        try:
            ctx = run_task(task_name, handlers, mode, generate_report)
            results.append(ctx)
            
            # Print brief summary
            score = ctx.checkpoints.get("score", 0)
            max_score = ctx.checkpoints.get("max_score", 0)
            status = "✅ PASSED" if score == max_score else "❌ FAILED"
            print(f"\n{task_name}: {status} ({score}/{max_score})")
        except Exception as e:
            print(f"\n{task_name}: ❌ ERROR - {str(e)[:100]}")
    
    # Print summary
    print("\n" + "=" * 60)
    print("Summary")
    print("=" * 60)
    
    total_score = 0
    total_max = 0
    passed = 0
    failed = 0
    
    for ctx in results:
        score = ctx.checkpoints.get("score", 0)
        max_score = ctx.checkpoints.get("max_score", 0)
        total_score += score
        total_max += max_score
        
        if score == max_score:
            passed += 1
        else:
            failed += 1
    
    print(f"\nTasks Passed: {passed}")
    print(f"Tasks Failed: {failed}")
    print(f"Total Score: {total_score}/{total_max}")
    if total_max > 0:
        print(f"Overall: {total_score/total_max*100:.1f}%")
    
    return results


def main():
    parser = argparse.ArgumentParser(
        description="PM Task Runner - Run PM tasks from TheAgentCompany benchmark",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  full   - Full integration test: Green -> White -> Service
  direct - Direct white agent test: bypass Green agent  
  verify - Verification only: check service state without running agents

Examples:
  python run_pm_task.py --list                           # List available tasks
  python run_pm_task.py --task pm-send-hello-message     # Run single task
  python run_pm_task.py --task pm-send-hello-message --mode verify
  python run_pm_task.py --all                            # Run all tasks
  python run_pm_task.py --all --report                   # Run all with reports
"""
    )
    
    # Task selection
    parser.add_argument(
        "--list", "-l",
        action="store_true",
        help="List all available PM tasks"
    )
    
    parser.add_argument(
        "--task", "-t",
        type=str,
        help="Run a specific task by name"
    )
    
    parser.add_argument(
        "--all", "-a",
        action="store_true",
        help="Run all available PM tasks"
    )
    
    # Execution options
    parser.add_argument(
        "--mode", "-m",
        choices=["full", "direct", "verify"],
        default="full",
        help="Execution mode (default: full)"
    )
    
    parser.add_argument(
        "--report", "-r",
        action="store_true",
        help="Generate markdown reports for each task"
    )
    
    args = parser.parse_args()
    
    # Discover available tasks
    handlers = discover_tasks()
    
    # Handle list command
    if args.list:
        list_available_tasks(handlers)
        return
    
    # Must specify either --task or --all
    if not args.task and not args.all:
        parser.print_help()
        print("\nError: Must specify either --task <name> or --all")
        sys.exit(1)
    
    # Run tasks
    if args.task:
        run_task(args.task, handlers, args.mode, args.report)
    elif args.all:
        run_all_tasks(handlers, args.mode, args.report)


if __name__ == "__main__":
    main()
