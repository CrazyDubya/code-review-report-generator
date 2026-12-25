#!/usr/bin/env python3
"""
Code Review Report Generator
Main script to generate comprehensive code review reports
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from code_analyzer import CODE_EXTENSIONS, CodeAnalyzer, extensions_for, load_ignore_patterns
from report_generator import (ReportGenerator, build_csv, build_sarif, compare_metrics,
                              quiet_summary, render_comparison)


def git_changed_files(repo_path: Path, base_ref: str) -> set:
    """Repository-relative paths added, copied, modified or renamed since base_ref."""
    def run(*cmd):
        return subprocess.run(['git', '-C', str(repo_path), *cmd],
                              capture_output=True, text=True)
    try:
        inside = run('rev-parse', '--is-inside-work-tree')
    except FileNotFoundError:
        raise SystemExit("Error: --git-diff needs git, which was not found on PATH")
    if inside.returncode != 0 or inside.stdout.strip() != 'true':
        raise SystemExit(f"Error: --git-diff needs a git repository, and {repo_path} is not one")
    if run('rev-parse', '--verify', '--quiet', base_ref + '^{commit}').returncode != 0:
        raise SystemExit(f"Error: --git-diff base ref not found: {base_ref}")
    top = Path(run('rev-parse', '--show-toplevel').stdout.strip()).resolve()
    diff = run('diff', '--name-only', '--diff-filter=ACMR', base_ref, '--', '.')
    if diff.returncode != 0:
        raise SystemExit(f"Error: git diff failed: {diff.stderr.strip()}")
    changed = set()
    for line in diff.stdout.splitlines():
        full = (top / line).resolve()
        try:
            changed.add(full.relative_to(repo_path).as_posix())
        except ValueError:
            continue
    return changed


def main():
    """Main entry point"""
    parser = argparse.ArgumentParser(
        description='Generate comprehensive code review reports for repositories'
    )
    parser.add_argument(
        'repository_path',
        nargs='?',
        default='.',
        help='Path to repository to analyze (default: current directory)'
    )
    parser.add_argument(
        '-o', '--output',
        default='CODE_REVIEW_REPORT.md',
        help='Output file path (default: CODE_REVIEW_REPORT.md)'
    )
    parser.add_argument(
        '-b', '--branch',
        default='main',
        help='Branch name to include in report (default: main)'
    )
    parser.add_argument(
        '-n', '--name',
        help='Repository name (default: derived from directory name)'
    )
    parser.add_argument(
        '--exclude',
        nargs='*',
        default=[],
        help='Additional directories to exclude from analysis'
    )
    parser.add_argument(
        '--format',
        choices=['markdown', 'json', 'sarif', 'csv'],
        default='markdown',
        help=('Report format (default: markdown); sarif suits GitHub code scanning, '
              'csv gives one row per file for spreadsheets')
    )
    parser.add_argument(
        '--git-diff',
        metavar='BASE_REF',
        help='Only analyze files added or changed since this git ref (e.g. origin/main)'
    )
    parser.add_argument(
        '--compare',
        metavar='BASELINE_JSON',
        help='Compare against a report saved earlier with --format json'
    )
    parser.add_argument(
        '--warn-lines', type=int, default=600,
        help='Files over this many lines are flagged as large (default: 600)'
    )
    parser.add_argument(
        '--critical-lines', type=int, default=2000,
        help='Files over this many lines are flagged as critical (default: 2000)'
    )
    parser.add_argument(
        '--fail-on-critical', action='store_true',
        help='Exit with status 1 when any file is over --critical-lines'
    )
    parser.add_argument(
        '--max-file-kb', type=int, default=None,
        help='Skip code files larger than this many kilobytes'
    )
    parser.add_argument(
        '--ignore-file', action='append', default=[],
        help='Extra gitignore-style file of paths to skip (repeatable)'
    )
    parser.add_argument(
        '-q', '--quiet', action='store_true',
        help='Print only a one-line summary (the report file is still written)'
    )
    parser.add_argument(
        '--only-lang', metavar='LANGS',
        help='Only analyze these languages, comma-separated (e.g. python,typescript)'
    )
    parser.add_argument(
        '--exclude-lang', metavar='LANGS',
        help='Skip these languages, comma-separated (e.g. ruby)'
    )
    parser.add_argument(
        '--include-generated', action='store_true',
        help='Also score minified and generated files (skipped by default)'
    )
    parser.add_argument(
        '--top', type=int, default=None, metavar='N',
        help='Rows in the largest-files and module tables (default: 20 and 15)'
    )
    parser.add_argument(
        '--no-gitignore', action='store_true',
        help="Don't read the repository's .gitignore and .reviewignore"
    )

    args = parser.parse_args()
    say = (lambda *a, **k: None) if args.quiet else print
    if args.warn_lines < 0 or args.critical_lines < args.warn_lines:
        parser.error('--critical-lines must be at least --warn-lines, and both must be non-negative')
    if args.max_file_kb is not None and args.max_file_kb <= 0:
        parser.error('--max-file-kb must be a positive number')
    if args.top is not None and args.top <= 0:
        parser.error('--top must be a positive number')
    extensions = None
    try:
        if args.only_lang:
            extensions = extensions_for(args.only_lang)
        if args.exclude_lang:
            extensions = (extensions if extensions is not None else set(CODE_EXTENSIONS))
            extensions -= extensions_for(args.exclude_lang)
    except ValueError as e:
        parser.error(str(e))
    
    # Validate repository path
    repo_path = Path(args.repository_path).resolve()
    if not repo_path.exists():
        print(f"Error: Repository path does not exist: {repo_path}", file=sys.stderr)
        sys.exit(1)
    
    if not repo_path.is_dir():
        print(f"Error: Repository path is not a directory: {repo_path}", file=sys.stderr)
        sys.exit(1)
    
    # Determine repository name
    repo_name = args.name or repo_path.name
    
    say(f"🔍 Analyzing repository: {repo_name}")
    say(f"   Path: {repo_path}")
    say(f"   Branch: {args.branch}")
    say()
    
    # Initialize analyzer with custom exclusions
    default_exclusions = {
        '.git', '__pycache__', 'node_modules', '.venv', 'venv',
        '.pytest_cache', '.mypy_cache', 'dist', 'build', '.cache',
        '.egg-info', 'htmlcov', '.tox', '.coverage', 'eggs',
        'lib', 'lib64', 'parts', 'sdist', 'var', 'wheels',
        '*.egg-info', '.installed.cfg', '*.egg'
    }
    exclusions = default_exclusions.union(set(args.exclude))
    
    ignore_patterns = []
    if not args.no_gitignore:
        for name in ('.gitignore', '.reviewignore'):
            ignore_patterns += load_ignore_patterns(repo_path / name)
    for extra in args.ignore_file:
        if not Path(extra).is_file():
            print(f"Error: ignore file not found: {extra}", file=sys.stderr)
            sys.exit(1)
        ignore_patterns += load_ignore_patterns(Path(extra))

    include_files = None
    if args.git_diff:
        include_files = git_changed_files(repo_path, args.git_diff)
        say(f"   Diff mode: {len(include_files)} file(s) changed since {args.git_diff}")
        say()

    baseline = None
    if args.compare:
        try:
            with open(args.compare, 'r', encoding='utf-8') as f:
                baseline = json.load(f)
        except (OSError, ValueError) as e:
            print(f"Error reading baseline {args.compare}: {e}", file=sys.stderr)
            sys.exit(1)
        baseline = baseline.get('metrics', baseline)

    analyzer = CodeAnalyzer(str(repo_path), exclude_dirs=exclusions,
                            include_files=include_files,
                            ignore_patterns=ignore_patterns,
                            max_file_kb=args.max_file_kb,
                            verbose=not args.quiet,
                            extensions=extensions,
                            include_generated=args.include_generated,
                            top=args.top)
    
    # Analyze repository
    say("📊 Analyzing code structure...")
    metrics = analyzer.analyze_repository()
    
    say(f"   ✓ Analyzed {metrics['code_files']} code files")
    say(f"   ✓ Found {metrics['total_classes']} classes")
    say(f"   ✓ Found {metrics['total_functions']} functions")
    say(f"   ✓ Total lines: {metrics['total_lines']:,}")
    say()
    
    # Generate report
    say("📝 Generating comprehensive report...")
    generator = ReportGenerator(repo_name, args.branch,
                                warn_lines=args.warn_lines,
                                critical_lines=args.critical_lines)
    delta = compare_metrics(metrics, baseline) if baseline is not None else None
    if args.format == 'sarif':
        report = json.dumps(build_sarif(analyzer.file_metrics, args.warn_lines,
                                        args.critical_lines), indent=2) + "\n"
    elif args.format == 'csv':
        report = build_csv(analyzer.file_metrics, args.warn_lines, args.critical_lines)
    elif args.format == 'json':
        payload = {
            'repository': repo_name,
            'branch': args.branch,
            'review_date': generator.review_date,
            'git_diff_base': args.git_diff,
            'thresholds': {'warn_lines': args.warn_lines, 'critical_lines': args.critical_lines},
            'metrics': metrics,
        }
        if delta is not None:
            payload['comparison'] = delta
        report = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    else:
        report = generator.generate_full_report(metrics)
        if args.git_diff:
            report = (f"> **Diff mode**: only files added or changed since `{args.git_diff}` "
                      f"({len(include_files)} file(s)) are included.\n\n") + report
        if delta is not None:
            report = report.rstrip("\n") + "\n\n" + render_comparison(delta) + "\n"
    
    # Write report to file
    output = args.output
    if args.format != 'markdown' and output == 'CODE_REVIEW_REPORT.md':
        output = 'CODE_REVIEW_REPORT.' + args.format
    output_path = Path(output)
    try:
        # csv rows already end in \r\n (RFC 4180), so don't translate newlines.
        with open(output_path, 'w', encoding='utf-8',
                  newline='' if args.format == 'csv' else None) as f:
            f.write(report)
        say(f"   ✓ Report written to: {output_path.resolve()}")
    except Exception as e:
        print(f"Error writing report: {e}", file=sys.stderr)
        sys.exit(1)
    
    say()
    say("✅ Code review report generated successfully!")
    say()
    
    # Print summary
    say("=" * 60)
    say("SUMMARY")
    say("=" * 60)
    say(f"Total Files:      {metrics['total_files']:>8,}")
    say(f"Code Files:       {metrics['code_files']:>8,}")
    say(f"Total Lines:      {metrics['total_lines']:>8,}")
    say(f"Classes:          {metrics['total_classes']:>8,}")
    say(f"Functions:        {metrics['total_functions']:>8,}")
    say(f"TODO Items:       {metrics['total_todos']:>8,}")
    say(f"FIXME Items:      {metrics['total_fixmes']:>8,}")
    say("=" * 60)

    if args.quiet:
        print(quiet_summary(metrics, analyzer.file_metrics, args.warn_lines, args.critical_lines))

    critical = [f for f in metrics['largest_files'] if f['lines'] > args.critical_lines]
    if args.fail_on_critical and critical:
        say(f"❌ {len(critical)} file(s) over {args.critical_lines} lines "
              f"(largest: {critical[0]['path']}, {critical[0]['lines']} lines)", file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
