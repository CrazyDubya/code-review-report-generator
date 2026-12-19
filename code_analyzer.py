#!/usr/bin/env python3
"""
Code Analyzer Module
Analyzes repository structure and generates comprehensive metrics
"""

import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Set
from collections import defaultdict, Counter
from dataclasses import dataclass, field
import fnmatch
import json


# Patterns are compiled once at import time instead of on every file.
PY_CLASS = re.compile(r'^\s*class\s+\w+')
PY_FUNC = re.compile(r'^\s*(?:async\s+)?def\s+\w+')
PY_IMPORT = re.compile(r'^\s*(?:from\s+([\w.]+)\s+)?import\s+([\w.,\s]+)')
JS_CLASS = re.compile(r'^\s*(?:export\s+)?(?:default\s+)?class\s+\w+')
JS_FUNC = re.compile(r'^\s*(?:export\s+)?(?:async\s+)?(?:function\s+\w+|const\s+\w+\s*=\s*(?:async\s+)?.*=>)')
JS_IMPORT = re.compile(r'^\s*import\s+.*from\s+[\'"](.+?)[\'"]')

# Go, Rust and Java: class-like declarations, functions and imported packages.
LANGUAGE_PATTERNS = {
    '.go': {
        'class': re.compile(r'^\s*type\s+\w+\s+(?:struct|interface)\b'),
        'func': re.compile(r'^\s*func\s+(?:\([^)]*\)\s*)?\w+\s*[\[(]'),
        'import': re.compile(r'^\s*(?:import\s+)?(?:\w+\s+)?"([^"]+)"\s*$'),
        'comment': ('//', '/*', '*'),
    },
    '.rs': {
        'class': re.compile(r'^\s*(?:pub(?:\([^)]*\))?\s+)?(?:struct|enum|trait)\s+\w+'),
        'func': re.compile(r'^\s*(?:pub(?:\([^)]*\))?\s+)?(?:const\s+)?(?:async\s+)?(?:unsafe\s+)?(?:extern\s+"[^"]*"\s+)?fn\s+\w+'),
        'import': re.compile(r'^\s*(?:pub\s+)?(?:use|extern\s+crate)\s+([\w]+)'),
        'comment': ('//', '/*', '*'),
    },
    '.java': {
        'class': re.compile(r'^\s*(?:(?:public|private|protected|abstract|final|static|sealed)\s+)*(?:class|interface|enum|record)\s+\w+'),
        'func': re.compile(r'^\s*(?:(?:public|private|protected|static|final|abstract|synchronized|native|default)\s+)+[\w<>\[\],.? ]+\s+\w+\s*\([^;]*$'),
        'import': re.compile(r'^\s*import\s+(?:static\s+)?([\w]+)'),
        'comment': ('//', '/*', '*'),
    },
}

CODE_EXTENSIONS = ('.py', '.js', '.jsx', '.ts', '.tsx', '.java', '.go', '.rs', '.rb')
RUST_LOCAL_IMPORTS = {'crate', 'self', 'super'}
BINARY_SNIFF_BYTES = 8192


def is_binary_file(file_path: Path) -> bool:
    """A file with a NUL byte in its first 8 KB is treated as binary."""
    try:
        with open(file_path, 'rb') as f:
            return b'\0' in f.read(BINARY_SNIFF_BYTES)
    except OSError:
        return False


def count_markers(lines: List[str], prefixes: Tuple[str, ...]) -> Tuple[int, int]:
    """Count TODO and FIXME markers in comment lines (same rules for every language)."""
    todos = fixmes = 0
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith(prefixes):
            continue
        upper = line.upper()
        if 'TODO:' in upper or ('TODO' in upper and 'COUNT' not in upper and 'FIXME' not in upper):
            todos += 1
        if 'FIXME:' in upper or ('FIXME' in upper and 'COUNT' not in upper and 'TODO' not in upper):
            fixmes += 1
    return todos, fixmes


def load_ignore_patterns(path: Path) -> List[str]:
    """Read gitignore-style patterns (comments and negations are skipped)."""
    patterns = []
    try:
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith('#') or line.startswith('!'):
                    continue
                patterns.append(line)
    except OSError:
        pass
    return patterns


@dataclass
class FileMetrics:
    """Metrics for a single file"""
    path: str
    lines: int
    classes: int
    functions: int
    imports: List[str] = field(default_factory=list)
    todos: int = 0
    fixmes: int = 0


@dataclass
class ModuleMetrics:
    """Metrics for a module/directory"""
    name: str
    files: int = 0
    lines: int = 0
    classes: int = 0
    functions: int = 0


class CodeAnalyzer:
    """Analyzes code repository structure and metrics"""
    
    def __init__(self, root_path: str, exclude_dirs: Set[str] = None,
                 include_files: Optional[Set[str]] = None,
                 ignore_patterns: Optional[List[str]] = None,
                 max_file_kb: Optional[int] = None,
                 verbose: bool = True):
        self.root_path = Path(root_path)
        self.verbose = verbose
        # When set, only these repository-relative paths are analyzed (e.g. --git-diff).
        self.include_files = set(include_files) if include_files is not None else None
        self.ignore_patterns = list(ignore_patterns or [])
        self.max_file_kb = max_file_kb
        self.skipped_files: List[Dict[str, str]] = []
        self.exclude_dirs = exclude_dirs or {
            '.git', '__pycache__', 'node_modules', '.venv', 'venv',
            '.pytest_cache', '.mypy_cache', 'dist', 'build', '.cache',
            '.egg-info', 'htmlcov', '.tox'
        }
        self.file_metrics: List[FileMetrics] = []
        self.module_metrics: Dict[str, ModuleMetrics] = {}
        
    def should_exclude(self, path: Path) -> bool:
        """Check if path should be excluded"""
        # Exclusions belong to the selected repository, not its host path.
        # An ancestor (or the selected root itself) may legitimately be named
        # build, lib, node_modules, etc.
        try:
            parts = path.relative_to(self.root_path).parts
        except ValueError:
            # Public callers historically received a boolean for arbitrary
            # paths, including those outside the selected repository.
            parts = path.parts
        return any(excluded in parts for excluded in self.exclude_dirs)

    def is_ignored(self, rel_path: str, is_dir: bool = False) -> bool:
        """Match a repository-relative POSIX path against gitignore-style patterns."""
        if not self.ignore_patterns:
            return False
        name = rel_path.rsplit('/', 1)[-1]
        for pattern in self.ignore_patterns:
            dir_only = pattern.endswith('/')
            pat = pattern.rstrip('/')
            if dir_only and not is_dir:
                # A directory pattern still covers files inside that directory.
                if any(fnmatch.fnmatch(part, pat) for part in rel_path.split('/')[:-1]):
                    return True
                continue
            if '/' in pat:
                anchored = pat.lstrip('/')
                if fnmatch.fnmatch(rel_path, anchored) or rel_path.startswith(anchored + '/'):
                    return True
            elif fnmatch.fnmatch(name, pat):
                return True
        return False
    
    def analyze_python_file(self, file_path: Path) -> FileMetrics:
        """Analyze a Python file for metrics"""
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
                lines = content.split('\n')
        except Exception as e:
            print(f"Error reading {file_path}: {e}", file=sys.stderr)
            return FileMetrics(path=str(file_path), lines=0, classes=0, functions=0)
        
        
        classes = sum(1 for line in lines if PY_CLASS.match(line))
        functions = sum(1 for line in lines if PY_FUNC.match(line))

        imports = []
        for line in lines:
            match = PY_IMPORT.match(line)
            if match:
                if match.group(1):  # from X import Y
                    imports.append(match.group(1).split('.')[0])
                else:  # import X
                    for imp in match.group(2).split(','):
                        # Drop an "as alias" so "import numpy as np" counts as numpy.
                        name = imp.strip().split()[0] if imp.strip() else ''
                        if name:
                            imports.append(name.split('.')[0])

        # Count TODOs and FIXMEs (only in actual action comments, not descriptions)
        todos, fixmes = count_markers(lines, ('#',))

        return FileMetrics(
            path=str(file_path.relative_to(self.root_path)),
            lines=len(lines),
            classes=classes,
            functions=functions,
            imports=imports,
            todos=todos,
            fixmes=fixmes
        )
    
    def analyze_javascript_file(self, file_path: Path) -> FileMetrics:
        """Analyze a JavaScript/TypeScript file for metrics"""
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
                lines = content.split('\n')
        except Exception as e:
            print(f"Error reading {file_path}: {e}", file=sys.stderr)
            return FileMetrics(path=str(file_path), lines=0, classes=0, functions=0)
        
        classes = sum(1 for line in lines if JS_CLASS.match(line))
        # Function declarations, arrow functions, async variants
        functions = sum(1 for line in lines if JS_FUNC.match(line))

        imports = []
        for line in lines:
            match = JS_IMPORT.match(line)
            if match:
                imp = match.group(1)
                if not imp.startswith('.'):  # External import
                    imports.append(imp.split('/')[0])

        todos, fixmes = count_markers(lines, ('//', '/*', '*'))

        return FileMetrics(
            path=str(file_path.relative_to(self.root_path)),
            lines=len(lines),
            classes=classes,
            functions=functions,
            imports=imports,
            todos=todos,
            fixmes=fixmes
        )
    
    def analyze_pattern_file(self, file_path: Path, patterns: Dict) -> FileMetrics:
        """Analyze a Go, Rust or Java file with that language's patterns."""
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                lines = f.read().split('\n')
        except Exception as e:
            print(f"Error reading {file_path}: {e}", file=sys.stderr)
            return FileMetrics(path=str(file_path), lines=0, classes=0, functions=0)

        classes = sum(1 for line in lines if patterns['class'].match(line))
        functions = sum(1 for line in lines if patterns['func'].match(line))

        ext = file_path.suffix.lower()
        imports = []
        in_go_block = False
        for line in lines:
            stripped = line.strip()
            if ext == '.go':
                # Go imports are either one line or a parenthesised block.
                if stripped.startswith('import ('):
                    in_go_block = True
                    continue
                if in_go_block and stripped == ')':
                    in_go_block = False
                    continue
                if not (in_go_block or stripped.startswith('import ')):
                    continue
            match = patterns['import'].match(line)
            if not match:
                continue
            name = match.group(1)
            if ext == '.go':
                name = name.split('/')[0]
            elif ext == '.rs' and name in RUST_LOCAL_IMPORTS:
                continue
            imports.append(name)

        todos, fixmes = count_markers(lines, patterns['comment'])
        return FileMetrics(
            path=str(file_path.relative_to(self.root_path)),
            lines=len(lines),
            classes=classes,
            functions=functions,
            imports=imports,
            todos=todos,
            fixmes=fixmes
        )

    def analyze_file(self, file_path: Path) -> FileMetrics:
        """Analyze a file based on its extension"""
        ext = file_path.suffix.lower()
        
        if ext == '.py':
            return self.analyze_python_file(file_path)
        elif ext in ['.js', '.jsx', '.ts', '.tsx']:
            return self.analyze_javascript_file(file_path)
        elif ext in LANGUAGE_PATTERNS:
            return self.analyze_pattern_file(file_path, LANGUAGE_PATTERNS[ext])
        else:
            # Just count lines for other files
            try:
                with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                    lines = len(f.readlines())
            except OSError:
                lines = 0
            return FileMetrics(
                path=str(file_path.relative_to(self.root_path)),
                lines=lines,
                classes=0,
                functions=0
            )
    
    def analyze_repository(self) -> Dict[str, any]:
        """Analyze entire repository and return comprehensive metrics"""
        if self.verbose:
            print(f"Analyzing repository at: {self.root_path}")
        
        # File type counters
        file_types = Counter()
        total_files = 0
        
        # Walk through repository
        for root, dirs, files in os.walk(self.root_path):
            # Filter out excluded directories
            root_path = Path(root)
            rel_root = root_path.relative_to(self.root_path).as_posix()
            rel_root = '' if rel_root == '.' else rel_root + '/'
            dirs[:] = sorted(
                d for d in dirs
                if d not in self.exclude_dirs and not self.is_ignored(rel_root + d, is_dir=True)
            )

            if self.should_exclude(root_path):
                continue

            for file in sorted(files):
                file_path = root_path / file
                rel_path = rel_root + file
                if self.include_files is not None and rel_path not in self.include_files:
                    continue
                if self.is_ignored(rel_path):
                    continue
                total_files += 1
                
                # Count file types
                ext = file_path.suffix.lower()
                if ext:
                    file_types[ext] += 1
                
                # Analyze code files (excluding markdown to avoid false TODO/FIXME detection)
                if ext in CODE_EXTENSIONS:
                    if self.max_file_kb is not None:
                        try:
                            size = file_path.stat().st_size
                        except OSError:
                            size = 0
                        if size > self.max_file_kb * 1024:
                            self.skipped_files.append({'path': rel_path, 'reason': f'larger than {self.max_file_kb} KB'})
                            continue
                    if is_binary_file(file_path):
                        self.skipped_files.append({'path': rel_path, 'reason': 'binary'})
                        continue
                    metrics = self.analyze_file(file_path)
                    self.file_metrics.append(metrics)
                    
                    # Aggregate by module
                    module_name = str(file_path.parent.relative_to(self.root_path))
                    if module_name == '.':
                        module_name = 'root'
                    
                    if module_name not in self.module_metrics:
                        self.module_metrics[module_name] = ModuleMetrics(name=module_name)
                    
                    mod = self.module_metrics[module_name]
                    mod.files += 1
                    mod.lines += metrics.lines
                    mod.classes += metrics.classes
                    mod.functions += metrics.functions
        
        return self.compile_results(file_types, total_files)
    
    def compile_results(self, file_types: Counter, total_files: int) -> Dict:
        """Compile all analysis results"""
        # Sort files by size
        # Ties are broken by path so the same tree always gives the same report.
        sorted_files = sorted(self.file_metrics, key=lambda x: (-x.lines, x.path))
        
        # Calculate totals
        total_lines = sum(f.lines for f in self.file_metrics)
        total_classes = sum(f.classes for f in self.file_metrics)
        total_functions = sum(f.functions for f in self.file_metrics)
        total_todos = sum(f.todos for f in self.file_metrics)
        total_fixmes = sum(f.fixmes for f in self.file_metrics)
        
        # Aggregate imports
        all_imports = []
        for f in self.file_metrics:
            all_imports.extend(f.imports)
        import_counts = Counter(all_imports)
        
        # Sort modules by lines
        sorted_modules = sorted(
            self.module_metrics.values(),
            key=lambda x: (-x.lines, x.name)
        )
        
        return {
            'total_files': total_files,
            'code_files': len(self.file_metrics),
            'total_lines': total_lines,
            'total_classes': total_classes,
            'total_functions': total_functions,
            'total_todos': total_todos,
            'total_fixmes': total_fixmes,
            'file_types': dict(file_types.most_common()),
            'largest_files': [
                {
                    'path': f.path,
                    'lines': f.lines,
                    'classes': f.classes,
                    'functions': f.functions
                }
                for f in sorted_files[:20]
            ],
            'modules': [
                {
                    'name': m.name,
                    'files': m.files,
                    'lines': m.lines,
                    'classes': m.classes,
                    'functions': m.functions
                }
                for m in sorted_modules[:15]
            ],
            'top_imports': dict(sorted(import_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:20]),
            'all_file_lines': {f.path: f.lines for f in self.file_metrics},
            'skipped_files': self.skipped_files,
        }


def main():
    """Main entry point for testing"""
    import sys
    
    if len(sys.argv) > 1:
        repo_path = sys.argv[1]
    else:
        repo_path = '.'
    
    analyzer = CodeAnalyzer(repo_path)
    results = analyzer.analyze_repository()
    
    print(json.dumps(results, indent=2))


if __name__ == '__main__':
    main()
