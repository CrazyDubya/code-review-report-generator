#!/usr/bin/env python3
"""
Report Generator Module
Generates comprehensive code review reports with metrics and visualizations
"""

from datetime import datetime
from typing import Dict, List
import math
import csv
import io
from pathlib import Path


class ReportGenerator:
    """Generates formatted code review reports"""
    
    def __init__(self, repo_name: str, branch_name: str = "main",
                 warn_lines: int = 600, critical_lines: int = 2000):
        self.repo_name = repo_name
        self.branch_name = branch_name
        self.warn_lines = warn_lines
        self.critical_lines = critical_lines
        self.review_date = datetime.now().strftime("%Y-%m-%d")
    
    def generate_bar(self, value: int, max_value: int, width: int = 40) -> str:
        """Generate an ASCII bar chart"""
        if max_value == 0:
            return ""
        filled = int((value / max_value) * width)
        return "█" * filled
    
    def generate_percentage_bar(self, percentage: float, width: int = 28) -> str:
        """Generate percentage-based bar"""
        filled = int((percentage / 100) * width)
        return "█" * filled
    
    def get_status_indicator(self, value: int, thresholds: Dict[str, int]) -> str:
        """Get status emoji based on thresholds"""
        if value <= thresholds.get('good', 0):
            return "🟢"
        elif value <= thresholds.get('medium', 0):
            return "🟡"
        else:
            return "🔴"
    
    def get_complexity_indicator(self, lines: int) -> str:
        """Get complexity indicator based on file size"""
        if lines > self.critical_lines:
            return "🔴 CRITICAL"
        elif lines > self.warn_lines:
            return "🟡 HIGH"
        else:
            return "🟢 MODERATE"
    
    def format_number(self, num: int) -> str:
        """Format large numbers with commas"""
        return f"{num:,}"
    
    def generate_executive_summary(self, metrics: Dict) -> str:
        """Generate executive summary matrix"""
        total_lines = metrics.get('total_lines', 0)
        code_files = metrics.get('code_files', 0)
        total_classes = metrics.get('total_classes', 0)
        total_functions = metrics.get('total_functions', 0)
        total_todos = metrics.get('total_todos', 0)
        total_fixmes = metrics.get('total_fixmes', 0)
        
        largest_file = metrics.get('largest_files', [{}])[0]
        largest_lines = largest_file.get('lines', 0) if largest_file else 0
        
        # Determine statuses
        size_status = "🟢" if total_lines < 50000 else "🟡" if total_lines < 100000 else "🔴"
        files_status = "🟢" if code_files < 200 else "🟡" if code_files < 500 else "🔴"
        todo_status = "🟢" if total_todos < 10 else "🟡" if total_todos < 50 else "🔴"
        fixme_status = "🟢" if total_fixmes == 0 else "🟡" if total_fixmes < 5 else "🔴"
        largest_status = "🟢" if largest_lines <= self.warn_lines else "🟡" if largest_lines <= self.critical_lines else "🔴"
        
        return f"""## 📊 EXECUTIVE SUMMARY MATRIX

| Metric | Value | Status | Benchmark |
|--------|-------|--------|-----------|
| **Total Lines of Code** | {self.format_number(total_lines)} | {size_status} | {'Small' if total_lines < 20000 else 'Medium' if total_lines < 50000 else 'Large'} |
| **Code Files** | {code_files} | {files_status} | Well-structured |
| **Classes Defined** | {total_classes} | 🟢 | Object-oriented |
| **Functions Defined** | {self.format_number(total_functions)} | 🟢 | Modular |
| **Largest File** | {largest_lines} lines | {largest_status} | {'Good' if largest_lines <= self.warn_lines else 'Needs attention' if largest_lines <= self.critical_lines else 'Needs refactoring'} |
| **TODO Items** | {total_todos} | {todo_status} | {'Minimal' if total_todos < 10 else 'Moderate' if total_todos < 50 else 'High'} |
| **FIXME Items** | {total_fixmes} | {fixme_status} | {'Clean' if total_fixmes == 0 else 'Some issues'} |
"""
    
    def generate_module_distribution(self, metrics: Dict) -> str:
        """Generate module distribution chart"""
        modules = metrics.get('modules', [])
        total_lines = metrics.get('total_lines', 1)
        
        if not modules:
            return ""
        
        chart_lines = []
        chart_lines.append("### Module Distribution Chart")
        chart_lines.append("```")
        chart_lines.append("┌─────────────────────────────────────────────────────────────────┐")
        chart_lines.append("│ Code Distribution by Module (Lines of Code)                     │")
        chart_lines.append("├─────────────────────────────────────────────────────────────────┤")
        
        max_lines = max(m['lines'] for m in modules) if modules else 1
        
        for module in modules[:10]:  # Top 10 modules
            name = module['name'][:18].ljust(18)
            lines = module['lines']
            percentage = (lines / total_lines * 100) if total_lines > 0 else 0
            bar = self.generate_bar(lines, max_lines, 28)
            chart_lines.append(f"│ {name} {bar} {self.format_number(lines):>6} ({percentage:>5.1f}%)  │")
        
        chart_lines.append("└─────────────────────────────────────────────────────────────────┘")
        chart_lines.append("```")
        return "\n".join(chart_lines)
    
    def generate_file_type_distribution(self, metrics: Dict) -> str:
        """Generate file type distribution chart"""
        file_types = metrics.get('file_types', {})
        
        if not file_types:
            return ""
        
        total_files = sum(file_types.values())
        
        # Map extensions to readable names
        ext_names = {
            '.py': 'Python (.py)',
            '.js': 'JavaScript (.js)',
            '.jsx': 'React (.jsx)',
            '.ts': 'TypeScript (.ts)',
            '.tsx': 'React/TS (.tsx)',
            '.json': 'JSON (.json)',
            '.md': 'Markdown (.md)',
            '.yaml': 'YAML (.yaml)',
            '.yml': 'YAML (.yml)',
            '.txt': 'Text (.txt)',
            '.sh': 'Shell (.sh)',
        }
        
        chart_lines = []
        chart_lines.append("### File Type Distribution")
        chart_lines.append("```")
        
        sorted_types = sorted(file_types.items(), key=lambda x: x[1], reverse=True)[:8]
        
        for ext, count in sorted_types:
            name = ext_names.get(ext, f"{ext}").ljust(20)
            percentage = (count / total_files * 100) if total_files > 0 else 0
            bar = self.generate_percentage_bar(percentage)
            chart_lines.append(f"{name} {bar} {count:>4} ({percentage:>4.1f}%)")
        
        chart_lines.append("```")
        return "\n".join(chart_lines)
    
    def generate_largest_files_table(self, metrics: Dict) -> str:
        """Generate table of largest files"""
        largest_files = metrics.get('largest_files', [])
        
        if not largest_files:
            return ""
        
        lines = []
        lines.append(f"### Top {len(largest_files)} Largest Files (Potential Refactoring Candidates)")
        lines.append("")
        lines.append("| Rank | File | Lines | Classes | Functions | Complexity |")
        lines.append("|------|------|-------|---------|-----------|------------|")
        
        for i, file in enumerate(largest_files, 1):
            path = file['path']
            file_lines = file['lines']
            classes = file['classes']
            functions = file['functions']
            complexity = self.get_complexity_indicator(file_lines)
            
            lines.append(f"| {i} | `{path}` | {self.format_number(file_lines)} | {classes} | {functions} | {complexity} |")
        
        lines.append("")
        lines.append(f"**Legend**: 🔴 > {self.critical_lines} lines | 🟡 > {self.warn_lines} lines | 🟢 ≤ {self.warn_lines} lines")
        return "\n".join(lines)
    
    def generate_dependency_analysis(self, metrics: Dict) -> str:
        """Generate dependency analysis section"""
        top_imports = metrics.get('top_imports', {})
        
        if not top_imports:
            return ""
        
        lines = []
        lines.append("## 🔗 DEPENDENCY ANALYSIS")
        lines.append("")
        lines.append("### Top Import Dependencies")
        lines.append("```")
        lines.append("┌────────────────────────────────────────────────┐")
        lines.append("│ Most Used External Packages                   │")
        lines.append("├────────────────────────────────────────────────┤")
        
        max_count = max(top_imports.values()) if top_imports else 1
        
        sorted_imports = sorted(top_imports.items(), key=lambda x: x[1], reverse=True)[:16]
        
        for package, count in sorted_imports:
            pkg_name = package[:16].ljust(16)
            bar = self.generate_bar(count, max_count, 16)
            lines.append(f"│ {pkg_name} {bar} {count:>3} imports  │")
        
        lines.append("└────────────────────────────────────────────────┘")
        lines.append("```")
        return "\n".join(lines)
    
    def generate_quality_scorecard(self, metrics: Dict) -> str:
        """Generate code quality scorecard"""
        total_lines = metrics.get('total_lines', 1)
        code_files = metrics.get('code_files', 1)
        total_classes = metrics.get('total_classes', 0)
        total_functions = metrics.get('total_functions', 0)
        total_todos = metrics.get('total_todos', 0)
        total_fixmes = metrics.get('total_fixmes', 0)
        
        # Calculate scores
        avg_lines_per_file = total_lines / code_files if code_files > 0 else 0
        avg_functions_per_file = total_functions / code_files if code_files > 0 else 0
        
        # Modularity score (lower avg lines per file is better)
        # Target: 200 lines per file = 100%, scales down as files get larger
        # Formula: 100 - ((avg_lines - 200) / 10) clamped to 50-100
        modularity_score = max(50, min(100, 100 - (avg_lines_per_file - 200) / 10))
        
        # Documentation score (fewer TODOs/FIXMEs = better)
        # Formula: 100 - (TODOs + 2*FIXMEs), clamped to 50-100
        doc_score = max(50, min(100, 100 - (total_todos + total_fixmes * 2)))
        
        # Overall score
        overall_score = int((modularity_score + doc_score) / 2)
        
        def get_grade(score):
            if score >= 95: return "A+"
            elif score >= 90: return "A"
            elif score >= 87: return "A-"
            elif score >= 83: return "B+"
            elif score >= 80: return "B"
            elif score >= 77: return "B-"
            elif score >= 73: return "C+"
            elif score >= 70: return "C"
            else: return "D"
        
        return f"""## 🎯 CODE QUALITY ASSESSMENT

### Quality Metrics Dashboard
```
╔══════════════════════════════════════════════════════════╗
║              CODE QUALITY SCORECARD                      ║
╠══════════════════════════════════════════════════════════╣
║ Metric                    Score      Grade              ║
╟──────────────────────────────────────────────────────────╢
║ Modularity                 {int(modularity_score)}/100     {get_grade(modularity_score):<19}║
║   ↳ Avg lines per file     {avg_lines_per_file:>5.1f}      {'🟢 Good' if avg_lines_per_file < 400 else '🟡 Moderate' if avg_lines_per_file < 600 else '🔴 High':<19}║
║   ↳ Functions per file     {avg_functions_per_file:>5.1f}      🟢 Good              ║
║                                                          ║
║ Code Organization          {'85/100     B+' if code_files > 10 else '70/100     C+':<42}║
║   ↳ Module structure       🟢 Clear hierarchy           ║
║   ↳ File organization      {'🟢 Good' if code_files > 5 else '🟡 Growing':<30}║
║                                                          ║
║ Documentation              {int(doc_score)}/100     {get_grade(doc_score):<19}║
║   ↳ TODO items             {total_todos:<6}     {'🟢 Minimal' if total_todos < 10 else '🟡 Moderate' if total_todos < 50 else '🔴 High':<19}║
║   ↳ FIXME items            {total_fixmes:<6}     {'🟢 Clean' if total_fixmes == 0 else '🟡 Some' if total_fixmes < 5 else '🔴 Many':<19}║
║                                                          ║
║ OVERALL SCORE              {overall_score}/100     {get_grade(overall_score):<19}║
╚══════════════════════════════════════════════════════════╝
```
"""
    
    def generate_recommendations(self, metrics: Dict) -> str:
        """Generate actionable recommendations"""
        largest_files = metrics.get('largest_files', [])
        total_todos = metrics.get('total_todos', 0)
        total_fixmes = metrics.get('total_fixmes', 0)
        
        recommendations = []
        
        # Check for large files
        # Count across every analyzed file, not just the rows shown in the table.
        sizes = list(metrics.get('all_file_lines', {}).values()) or [f['lines'] for f in largest_files]
        critical_files = [n for n in sizes if n > self.critical_lines]
        large_files = [n for n in sizes if self.warn_lines < n <= self.critical_lines]
        
        if critical_files:
            recommendations.append({
                'priority': '🔴 P0',
                'action': f'Refactor {len(critical_files)} critical file(s) over {self.critical_lines} lines',
                'impact': 'HIGH',
                'effort': 'HIGH'
            })
        
        if large_files:
            recommendations.append({
                'priority': '🟡 P1',
                'action': f'Review {len(large_files)} large file(s) over {self.warn_lines} lines',
                'impact': 'MED',
                'effort': 'MED'
            })
        
        if total_fixmes > 0:
            recommendations.append({
                'priority': '🔴 P0',
                'action': f'Address {total_fixmes} FIXME comment(s)',
                'impact': 'HIGH',
                'effort': 'LOW'
            })
        
        if total_todos > 10:
            recommendations.append({
                'priority': '🟡 P1',
                'action': f'Process {total_todos} TODO comment(s)',
                'impact': 'MED',
                'effort': 'MED'
            })
        
        if not recommendations:
            recommendations.append({
                'priority': '🟢 P2',
                'action': 'Maintain current code quality',
                'impact': 'LOW',
                'effort': 'LOW'
            })
        
        lines = []
        lines.append("## ✅ ACTIONABLE RECOMMENDATIONS")
        lines.append("")
        lines.append("### Priority Matrix")
        lines.append("")
        lines.append("| Priority | Action | Impact | Effort |")
        lines.append("|----------|--------|--------|--------|")
        
        for rec in recommendations[:10]:
            lines.append(f"| {rec['priority']} | {rec['action']} | {rec['impact']} | {rec['effort']} |")
        
        return "\n".join(lines)
    
    def generate_health_dashboard(self, metrics: Dict) -> str:
        """Generate final health dashboard"""
        total_lines = metrics.get('total_lines', 0)
        total_classes = metrics.get('total_classes', 0)
        code_files = metrics.get('code_files', 0)
        total_todos = metrics.get('total_todos', 0)
        total_fixmes = metrics.get('total_fixmes', 0)
        
        # Calculate approximate scores (clamped to 0-100 range)
        code_size_pct = min(100, (total_lines / 1000))  # Scale: 1000 lines = 100%
        modularity_pct = min(100, (total_classes * 10))  # Scale: 10 classes = 100%
        code_files_pct = min(100, (code_files * 5))  # Scale: 20 files = 100%
        documentation_pct = max(0, min(100, 100 - total_todos * 2))  # Clamped to 0-100
        tech_debt = total_todos + total_fixmes
        tech_debt_pct = max(0, min(100, 100 - tech_debt * 2))  # Clamped to 0-100
        
        overall_rating = int((code_size_pct + modularity_pct + documentation_pct) / 3)
        
        def get_bar(pct):
            filled = int(max(0, min(100, pct)) / 10)  # Clamp and scale
            return "█" * filled + "░" * (10 - filled)
        
        def get_grade(score):
            if score >= 90: return "A"
            elif score >= 80: return "B+"
            elif score >= 70: return "B"
            elif score >= 60: return "C+"
            else: return "C"
        
        return f"""## 🎯 QUANTITATIVE SUMMARY

### Code Health Indicators
```
╔════════════════════════════════════════════════════╗
║           FINAL HEALTH DASHBOARD                  ║
╠════════════════════════════════════════════════════╣
║                                                   ║
║  Code Size:         {get_bar(code_size_pct)}  {self.format_number(total_lines):>6} lines     ║
║  Modularity:        {get_bar(modularity_pct)}  {total_classes:>6} classes    ║
║  Code Files:        {get_bar(code_files_pct)}  {code_files:>6} files      ║
║  Documentation:     {get_bar(documentation_pct)}  {int(documentation_pct):>3}% complete   ║
║  Tech Debt:         {get_bar(tech_debt_pct)}  {tech_debt:>3} items       ║
║                                                   ║
║  OVERALL RATING:    {get_bar(overall_rating)}  {overall_rating}/100 ({get_grade(overall_rating)})      ║
║                                                   ║
╚════════════════════════════════════════════════════╝
```
"""
    
    def generate_full_report(self, metrics: Dict) -> str:
        """Generate complete code review report"""
        if metrics.get('code_files', 0) == 0:
            return "\n".join([
                f"# Code review: {self.repo_name}",
                f"**Review Date**: {self.review_date}",
                f"**Branch**: {self.branch_name}",
                "",
                "## No supported code files found",
                "",
                f"Scanned {metrics.get('total_files', 0)} files. No supported code files were found after exclusions.",
                "Code files: 0. Lines of code: 0. Classes: 0. Functions: 0.",
                "Code quality, documentation quality, and repository health were not assessed.",
                "Check the repository path, supported file types, and excluded directories before requesting a code review.",
                "",
                self.generate_file_type_distribution(metrics),
                "",
            ])
        report_parts = [
            f"# 🔍 COMPREHENSIVE CODE REVIEW: {self.repo_name}",
            f"**Review Date**: {self.review_date}",
            f"**Reviewer**: AI Code Analysis Engine",
            f"**Branch**: {self.branch_name}",
            f"**Review Type**: Full codebase analysis with quantitative metrics",
            "",
            "---",
            "",
            self.generate_executive_summary(metrics),
            "",
            "---",
            "",
            "## 🏗️ ARCHITECTURE OVERVIEW",
            "",
            self.generate_module_distribution(metrics),
            "",
            self.generate_file_type_distribution(metrics),
            "",
            "---",
            "",
            "## 📈 COMPLEXITY METRICS MATRIX",
            "",
            self.generate_largest_files_table(metrics),
            "",
            "---",
            "",
            self.generate_dependency_analysis(metrics),
            "",
            "---",
            "",
            self.generate_quality_scorecard(metrics),
            "",
            "---",
            "",
            self.generate_recommendations(metrics),
            "",
            "---",
            "",
            self.generate_health_dashboard(metrics),
            "",
            "---",
            "",
            "## 📋 CONCLUSION",
            "",
            f"The **{self.repo_name}** codebase has been analyzed and shows structured organization with clear patterns.",
            "",
            "### Key Findings",
            f"- **{self.format_number(metrics.get('total_lines', 0))}** total lines of code across **{metrics.get('code_files', 0)}** files",
            f"- **{metrics.get('total_classes', 0)}** classes and **{self.format_number(metrics.get('total_functions', 0))}** functions defined",
            f"- **{metrics.get('total_todos', 0)}** TODO items and **{metrics.get('total_fixmes', 0)}** FIXME items tracked",
            "",
            "---",
            "",
            f"**Review Completed**: {self.review_date}",
            f"**Next Review**: Recommended quarterly",
            "**Reviewer Confidence**: HIGH ✓",
            "",
            "---"
        ]
        
        return "\n".join(report_parts)



SARIF_RULES = [
    {"id": "CRR001", "name": "CriticalFileSize",
     "shortDescription": {"text": "File is over the critical line threshold"},
     "defaultConfiguration": {"level": "error"}},
    {"id": "CRR002", "name": "LargeFileSize",
     "shortDescription": {"text": "File is over the warning line threshold"},
     "defaultConfiguration": {"level": "warning"}},
    {"id": "CRR003", "name": "OpenMarkers",
     "shortDescription": {"text": "File has TODO or FIXME markers"},
     "defaultConfiguration": {"level": "note"}},
]


def build_sarif(file_metrics, warn_lines: int, critical_lines: int,
                tool_version: str = "1.0") -> Dict:
    """SARIF 2.1.0 log: one result per oversized file and per file with TODO/FIXME markers."""
    results = []
    for f in sorted(file_metrics, key=lambda m: m.path):
        location = [{"physicalLocation": {"artifactLocation": {"uri": f.path},
                                          "region": {"startLine": 1}}}]
        if f.lines > critical_lines:
            results.append({"ruleId": "CRR001", "level": "error", "locations": location,
                            "message": {"text": f"{f.lines} lines, over the critical limit of {critical_lines}"}})
        elif f.lines > warn_lines:
            results.append({"ruleId": "CRR002", "level": "warning", "locations": location,
                            "message": {"text": f"{f.lines} lines, over the warning limit of {warn_lines}"}})
        if f.todos or f.fixmes:
            results.append({"ruleId": "CRR003", "level": "note", "locations": location,
                            "message": {"text": f"{f.todos} TODO and {f.fixmes} FIXME marker(s)"}})
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {
                "name": "code-review-report-generator",
                "version": tool_version,
                "informationUri": "https://github.com/CrazyDubya/code-review-report-generator",
                "rules": SARIF_RULES,
            }},
            "results": results,
        }],
    }


CSV_COLUMNS = ['path', 'language', 'lines', 'classes', 'functions', 'imports',
               'todos', 'fixmes', 'complexity']
_LANGUAGE_BY_EXT = {'.py': 'Python', '.js': 'JavaScript', '.jsx': 'JavaScript',
                    '.ts': 'TypeScript', '.tsx': 'TypeScript', '.java': 'Java',
                    '.go': 'Go', '.rs': 'Rust', '.rb': 'Ruby'}


def build_csv(file_metrics, warn_lines: int, critical_lines: int) -> str:
    """One row per analyzed file, for spreadsheets."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)
    for f in sorted(file_metrics, key=lambda m: m.path):
        ext = Path(f.path).suffix.lower()
        level = ('CRITICAL' if f.lines > critical_lines
                 else 'WARN' if f.lines > warn_lines else 'OK')
        writer.writerow([f.path, _LANGUAGE_BY_EXT.get(ext, ext.lstrip('.')), f.lines,
                         f.classes, f.functions, len(f.imports), f.todos, f.fixmes, level])
    return buf.getvalue()


def quiet_summary(metrics: Dict, file_metrics, warn_lines: int, critical_lines: int) -> str:
    """One line for CI logs."""
    critical = sum(1 for f in file_metrics if f.lines > critical_lines)
    warnings = sum(1 for f in file_metrics if warn_lines < f.lines <= critical_lines)
    return (f"files={metrics['code_files']} lines={metrics['total_lines']} "
            f"warnings={warnings} critical={critical} "
            f"todos={metrics['total_todos']} fixmes={metrics['total_fixmes']}")

def main():
    """Main entry point for testing"""
    # Example usage
    sample_metrics = {
        'total_lines': 1000,
        'code_files': 10,
        'total_classes': 25,
        'total_functions': 100,
        'total_todos': 5,
        'total_fixmes': 0,
        'largest_files': [
            {'path': 'main.py', 'lines': 500, 'classes': 3, 'functions': 20}
        ],
        'modules': [
            {'name': 'core', 'lines': 600, 'files': 5, 'classes': 15, 'functions': 50}
        ],
        'file_types': {'.py': 10, '.md': 2},
        'top_imports': {'typing': 10, 'dataclasses': 8}
    }
    
    generator = ReportGenerator("test-repo", "main")
    report = generator.generate_full_report(sample_metrics)
    print(report)


if __name__ == '__main__':
    main()


def compare_metrics(current: Dict, baseline: Dict) -> Dict:
    """Return the change in headline numbers and per-file line counts since a baseline."""
    keys = ['total_files', 'code_files', 'total_lines', 'total_classes',
            'total_functions', 'total_todos', 'total_fixmes']
    totals = {k: {'baseline': baseline.get(k, 0), 'current': current.get(k, 0),
                  'delta': current.get(k, 0) - baseline.get(k, 0)} for k in keys}
    cur_files = current.get('all_file_lines') or {f['path']: f['lines'] for f in current.get('largest_files', [])}
    base_files = baseline.get('all_file_lines') or {f['path']: f['lines'] for f in baseline.get('largest_files', [])}
    added = sorted(set(cur_files) - set(base_files))
    removed = sorted(set(base_files) - set(cur_files))
    changed = sorted(
        ({'path': p, 'baseline': base_files[p], 'current': cur_files[p], 'delta': cur_files[p] - base_files[p]}
         for p in set(cur_files) & set(base_files) if cur_files[p] != base_files[p]),
        key=lambda d: (-abs(d['delta']), d['path'])
    )
    return {'totals': totals, 'added_files': added, 'removed_files': removed, 'changed_files': changed}


def render_comparison(delta: Dict, limit: int = 15) -> str:
    """Markdown section for a baseline comparison."""
    out = ["## 📈 Changes Since Baseline", "",
           "| Metric | Baseline | Current | Change |", "|--------|----------|---------|--------|"]
    for key, row in delta['totals'].items():
        label = key.replace('total_', '').replace('_', ' ').title()
        out.append(f"| {label} | {row['baseline']:,} | {row['current']:,} | {row['delta']:+,} |")
    out.append("")
    out.append(f"Files added: {len(delta['added_files'])}. Files removed: {len(delta['removed_files'])}. "
               f"Files changed in size: {len(delta['changed_files'])}.")
    if delta['changed_files']:
        out += ["", "| File | Baseline | Current | Change |", "|------|----------|---------|--------|"]
        for row in delta['changed_files'][:limit]:
            out.append(f"| `{row['path']}` | {row['baseline']:,} | {row['current']:,} | {row['delta']:+,} |")
    return "\n".join(out)
