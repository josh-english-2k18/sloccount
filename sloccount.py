#!/usr/bin/env python3
"""
Sophisticated SLOCCount & COCOMO II Estimator
==============================================
A professional-grade tool for analyzing source code value, effort, and schedule.
"""

import os
import sys
import re
import math
import argparse
import hashlib
import subprocess
import fnmatch
import json
import csv
import time
import datetime
import multiprocessing
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Tuple, Set, Optional, Any
from concurrent.futures import ProcessPoolExecutor, as_completed

# --- Configuration & Constants ---

VERSION = "2.0.0"

# Broad Language Definitions
# Format: Extension -> (Language Name, Single Line Comment, Multi Line Start, Multi Line End)
# Complexity Keywords are handled separately for major families.
# Note: We use a more robust dictionary structure below.

@dataclass
class LanguageDef:
    name: str
    extensions: List[str]
    single_line: List[str]
    multi_line: List[Tuple[str, str]]
    complexity_keywords: List[str]
    filenames: List[str] = field(default_factory=list)

STD_COMPLEXITY = ['if ', 'if(', 'elif', 'else if', 'while', 'for', 'foreach', 'case', 'default', 'catch', '?', '&&', '||', ' or ', ' and ']
SQL_COMPLEXITY = ['JOIN', 'WHERE', 'GROUP BY', 'HAVING', 'UNION', 'CASE WHEN', 'EXISTS', 'SELECT', 'INSERT', 'UPDATE', 'DELETE']

LANGUAGES: Dict[str, LanguageDef] = {
    'python': LanguageDef('Python', ['.py', '.pyw', '.pyi'], ['#'], [('"""', '"""'), ("'''", "'''")], ['if ', 'elif ', 'for ', 'while ', 'except', 'with ', 'def ', 'class ', 'lambda']),
    'c': LanguageDef('C', ['.c', '.h'], ['//'], [('/*', '*/')], STD_COMPLEXITY),
    'cpp': LanguageDef('C++', ['.cpp', '.hpp', '.cc', '.hh', '.cxx', '.hxx', '.c++', '.ino'], ['//'], [('/*', '*/')], STD_COMPLEXITY),
    'java': LanguageDef('Java', ['.java', '.jav'], ['//'], [('/*', '*/')], STD_COMPLEXITY),
    'csharp': LanguageDef('C#', ['.cs'], ['//'], [('/*', '*/')], STD_COMPLEXITY),
    'javascript': LanguageDef('JavaScript', ['.js', '.mjs', '.cjs'], ['//'], [('/*', '*/')], STD_COMPLEXITY),
    'typescript': LanguageDef('TypeScript', ['.ts', '.tsx'], ['//'], [('/*', '*/')], STD_COMPLEXITY),
    'jsx': LanguageDef('JSX', ['.jsx'], ['//'], [('/*', '*/')], STD_COMPLEXITY),
    'go': LanguageDef('Go', ['.go'], ['//'], [('/*', '*/')], STD_COMPLEXITY),
    'rust': LanguageDef('Rust', ['.rs'], ['//'], [('/*', '*/')], ['if ', 'while ', 'for ', 'loop', 'match ', '&&', '||']),
    'swift': LanguageDef('Swift', ['.swift'], ['//'], [('/*', '*/')], STD_COMPLEXITY),
    'kotlin': LanguageDef('Kotlin', ['.kt', '.kts'], ['//'], [('/*', '*/')], STD_COMPLEXITY),
    'php': LanguageDef('PHP', ['.php', '.phtml'], ['//', '#'], [('/*', '*/')], STD_COMPLEXITY),
    'ruby': LanguageDef('Ruby', ['.rb', '.rake'], ['#'], [('=begin', '=end')], ['if ', 'elsif', 'unless', 'while', 'until', 'for', 'def ', 'module ', 'class '], filenames=['Gemfile', 'Rakefile']),
    'perl': LanguageDef('Perl', ['.pl', '.pm', '.t'], ['#'], [('=', '=cut')], ['if', 'elsif', 'unless', 'while', 'until', 'for', 'foreach', 'sub ']),
    'shell': LanguageDef('Shell', ['.sh', '.bash', '.zsh', '.fish', '.ksh'], ['#'], [], ['if ', 'elif', 'for ', 'while ', 'case ']),
    'sql': LanguageDef('SQL', ['.sql'], ['--', '#'], [('/*', '*/')], SQL_COMPLEXITY),
    'html': LanguageDef('HTML', ['.html', '.htm', '.xhtml'], [], [('<!--', '-->')], ['<script', '<form', ' onclick', ' onsubmit']),
    'css': LanguageDef('CSS', ['.css', '.scss', '.sass', '.less'], ['//'], [('/*', '*/')], ['@media', '@keyframes', '@import']),
    'yaml': LanguageDef('YAML', ['.yml', '.yaml'], ['#'], [], [], filenames=['docker-compose.yml']),
    'json': LanguageDef('JSON', ['.json'], [], [], []),
    'xml': LanguageDef('XML', ['.xml', '.xsd', '.svg'], [], [('<!--', '-->')], []),
    'lua': LanguageDef('Lua', ['.lua'], ['--'], [('--[[', ']]')], ['if ', 'elseif', 'while', 'for']),
    'scala': LanguageDef('Scala', ['.scala'], ['//'], [('/*', '*/')], STD_COMPLEXITY),
    'groovy': LanguageDef('Groovy', ['.groovy', '.gradle'], ['//'], [('/*', '*/')], STD_COMPLEXITY),
    'dart': LanguageDef('Dart', ['.dart'], ['//'], [('/*', '*/')], STD_COMPLEXITY),
    'objective-c': LanguageDef('Objective-C', ['.m', '.mm'], ['//'], [('/*', '*/')], STD_COMPLEXITY),
    'dockerfile': LanguageDef('Dockerfile', ['.dockerfile'], ['#'], [], ['RUN', 'CMD', 'ENTRYPOINT'], filenames=['Dockerfile']),
    'makefile': LanguageDef('Makefile', ['.mk'], ['#'], [], ['ifeq', 'ifneq', 'define'], filenames=['Makefile']),
    'cmake': LanguageDef('CMake', ['.cmake'], ['#'], [], ['if', 'elseif', 'foreach', 'while', 'macro', 'function'], filenames=['CMakeLists.txt']),
}

# Invert extensions for O(1) lookup
EXT_TO_LANG: Dict[str, str] = {}
FILENAME_TO_LANG: Dict[str, str] = {}

for key, lang in LANGUAGES.items():
    for ext in lang.extensions:
        EXT_TO_LANG[ext] = key
    for fname in lang.filenames:
        FILENAME_TO_LANG[fname] = key

# --- COCOMO II ---

@dataclass
class CocomoDrivers:
    # Scale Factors (SF)
    PREC: float = 3.72  # Precedentedness
    FLEX: float = 3.04  # Development Flexibility
    RESL: float = 4.24  # Architecture/Risk Resolution
    TEAM: float = 3.29  # Team Cohesion
    PMAT: float = 4.68  # Process Maturity

    # Effort Multipliers (EM)
    RELY: float = 1.0; DATA: float = 1.0; CPLX: float = 1.0
    RUSE: float = 1.0; DOCU: float = 1.0; TIME: float = 1.0
    STOR: float = 1.0; PVOL: float = 1.0; ACAP: float = 1.0
    PCAP: float = 1.0; PCON: float = 1.0; AEXP: float = 1.0
    PEXP: float = 1.0; LTEX: float = 1.0; TOOL: float = 1.0
    SITE: float = 1.0; SCED: float = 1.0

    def set_mode(self, mode: str):
        """Sets default Scale Factors based on project mode."""
        if mode == 'organic':
            # Familiar, stable, small team
            self.PREC = 3.72; self.FLEX = 3.04; self.RESL = 4.24; self.TEAM = 3.29; self.PMAT = 4.68
        elif mode == 'semidetached':
            # Intermediate
            self.PREC = 2.48; self.FLEX = 2.03; self.RESL = 2.83; self.TEAM = 2.19; self.PMAT = 3.12
        elif mode == 'embedded':
            # Tight constraints, complex
            self.PREC = 1.24; self.FLEX = 1.01; self.RESL = 1.41; self.TEAM = 1.10; self.PMAT = 1.56

    def calculate_E(self, B: float = 0.91) -> float:
        sum_sf = self.PREC + self.FLEX + self.RESL + self.TEAM + self.PMAT
        return B + 0.01 * sum_sf

    def calculate_EM(self) -> float:
        return (self.RELY * self.DATA * self.CPLX * self.RUSE * self.DOCU *
                self.TIME * self.STOR * self.PVOL *
                self.ACAP * self.PCAP * self.PCON * self.AEXP * self.PEXP * self.LTEX *
                self.TOOL * self.SITE * self.SCED)

# --- Analysis Classes ---

@dataclass
class FileStats:
    path: str
    language: str
    sloc: int = 0
    comments: int = 0
    blanks: int = 0
    complexity: int = 0
    is_generated: bool = False
    is_test: bool = False

@dataclass
class AnalysisResult:
    files: List[FileStats]
    total_sloc: int
    total_files: int
    languages: Dict[str, Dict[str, Any]]
    duplicates: int
    ignored: int
    duration: float
    timestamp: str
    git_info: Dict[str, Any] = field(default_factory=dict)

# --- Core Logic ---

class CodeAnalyzer:
    def __init__(self, mode: str = 'organic', salary: float = 123000.0, overhead: float = 2.4):
        self.mode = mode
        self.salary = salary
        self.overhead = overhead
        self.drivers = CocomoDrivers()
        self.drivers.set_mode(mode)

    def is_generated(self, content: str) -> bool:
        """Heuristic to detect generated files."""
        # Check first 500 chars (header)
        header = content[:1000].lower()
        markers = [
            'generated by', 'auto-generated', 'do not edit', 
            'created by', 'autogenerated', 'this file is generated'
        ]
        return any(m in header for m in markers)

    def analyze_file(self, file_path: str, lang_key: str) -> FileStats:
        stats = FileStats(path=file_path, language=lang_key)
        lang_def = LANGUAGES[lang_key]
        
        if 'test' in file_path.lower() or 'spec' in file_path.lower():
            stats.is_test = True

        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
            
            if self.is_generated(content):
                stats.is_generated = True
                return stats

            # Remove multi-line comments for SLOC/Complexity accuracy
            cleaned_content = content
            for start, end in lang_def.multi_line:
                # Naive regex replacement, can be improved but good for estimation
                pattern = re.escape(start) + r'.*?' + re.escape(end)
                cleaned_content = re.sub(pattern, '', cleaned_content, flags=re.DOTALL)
                # Count comment lines in the original content
                matches = re.findall(pattern, content, flags=re.DOTALL)
                for m in matches:
                    stats.comments += m.count('\n') + 1

            lines = cleaned_content.splitlines()
            for line in lines:
                interaction_line = line.strip()
                if not interaction_line:
                    stats.blanks += 1
                    continue

                # Single line comments
                is_comment = False
                for sl in lang_def.single_line:
                    if interaction_line.startswith(sl):
                        stats.comments += 1
                        is_comment = True
                        break
                
                if not is_comment:
                    stats.sloc += 1
                    # Complexity Scan
                    for kw in lang_def.complexity_keywords:
                        if kw in interaction_line:
                            stats.complexity += 1

        except Exception as e:
            # print(f"Error reading {file_path}: {e}", file=sys.stderr)
            pass
        
        return stats

def analyze_file_wrapper(args):
    """Picklable wrapper for process pool."""
    path, lang, analyzer = args
    return analyzer.analyze_file(path, lang)

class ProjectScanner:
    def __init__(self, root_paths: List[str], ignore_patterns: List[str] = None):
        self.root_paths = root_paths
        self.ignore = ignore_patterns or []
        self.ignore.extend(['.git', '.svn', '.hg', 'node_modules', 'venv', '.venv', '__pycache__', 'dist', 'build', 'target', 'vendor', '.idea', '.vscode'])
        self.file_list: List[Tuple[str, str]] = []

    def load_gitignore(self, path: str) -> List[str]:
        patterns = []
        git_ignore = os.path.join(path, '.gitignore')
        if os.path.exists(git_ignore):
            try:
                with open(git_ignore, 'r') as f:
                    for line in f:
                        l = line.strip()
                        if l and not l.startswith('#'):
                            patterns.append(l)
            except: pass
        return patterns

    def matches_ignore(self, path: str, root: str, patterns: List[str]) -> bool:
        rel_path = os.path.relpath(path, root)
        name = os.path.basename(path)
        
        # Check standard ignores
        if name in self.ignore: return True
        
        # Check gitignore patterns
        for pat in patterns:
            # Handle directory markers
            if pat.endswith('/'):
                if fnmatch.fnmatch(name + '/', pat): return True
                if fnmatch.fnmatch(rel_path + '/', pat): return True
            else:
                if fnmatch.fnmatch(name, pat): return True
                if fnmatch.fnmatch(rel_path, pat): return True
        return False

    def scan(self) -> List[Tuple[str, str]]:
        found_files = []
        for root_path in self.root_paths:
            gitignore_patterns = self.load_gitignore(root_path)
            
            for root, dirs, files in os.walk(root_path):
                # Filter dirs
                dirs[:] = [d for d in dirs if not d.startswith('.') and not self.matches_ignore(os.path.join(root, d), root_path, gitignore_patterns)]
                
                for file in files:
                    if file.startswith('.'): continue
                    full_path = os.path.join(root, file)
                    if self.matches_ignore(full_path, root_path, gitignore_patterns):
                        continue
                    
                    # Detect Language
                    lang_key = None
                    if file in FILENAME_TO_LANG:
                        lang_key = FILENAME_TO_LANG[file]
                    else:
                        _, ext = os.path.splitext(file)
                        if ext.lower() in EXT_TO_LANG:
                            lang_key = EXT_TO_LANG[ext.lower()]
                    
                    if lang_key:
                        found_files.append((full_path, lang_key))
        
        return found_files

# --- Reporting ---

def format_currency(amount: float) -> str:
    return "${:,.2f}".format(amount)

def format_number(n: int) -> str:
    return "{:,}".format(n)

def print_report(result: AnalysisResult, drivers: CocomoDrivers, salary: float, overhead: float, git_info: Dict[str, Any]):
    # Calculations
    ksloc = result.total_sloc / 1000.0
    
    # 1. Effort (Person-Months)
    A = 2.94
    E = drivers.calculate_E()
    EM = drivers.calculate_EM()
    effort_pm = A * (ksloc ** E) * EM
    
    # 2. Schedule (Months)
    C = 3.67
    D = 0.28
    B = 0.91
    schedule_months = C * (effort_pm ** (D + 0.2 * (E - B)))
    
    # 3. Cost
    person_cost_monthly = salary / 12.0
    total_cost = effort_pm * person_cost_monthly * overhead
    
    # 4. Staff
    avg_staff = effort_pm / schedule_months if schedule_months > 0 else 0

    print("\n" + "═" * 80)
    print("  ADVANCED PROJECT INTELLIGENCE (COCOMO II Post-Architecture Model)".center(80))
    print("  SLOCCount v" + VERSION + " | Analyzed at " + result.timestamp)
    print("═" * 80)

    # Summary Stats
    print(f"\n  {'Total Physical SLOC':<30} : {format_number(result.total_sloc)}")
    print(f"  {'Total Files':<30} : {format_number(result.total_files)}")
    print(f"  {'Processed in':<30} : {result.duration:.2f} seconds")
    
    if git_info and git_info.get('total_commits', 0) > 0:
         print(f"  {'Git Activity':<30} : {git_info['authors']} Authors, {git_info['total_commits']} Commits")
    
    # Language Breakdown
    print("\n  LANGUAGE DISTRIBUTION")
    print("  " + "─" * 76)
    print(f"  {'Language':<20} {'Files':<10} {'SLOC':<12} {'%':<6} {'Cplx':<8}")
    print("  " + "─" * 76)
    
    sorted_langs = sorted(result.languages.items(), key=lambda x: x[1]['sloc'], reverse=True)
    for lang, stats in sorted_langs:
        pct = (stats['sloc'] / result.total_sloc * 100) if result.total_sloc > 0 else 0
        print(f"  {lang:<20} {format_number(stats['files']):<10} {format_number(stats['sloc']):<12} {pct:>5.1f}% {format_number(stats['complexity']):<8}")
    print("  " + "─" * 76)

    # COCOMO II
    print("\n  COCOMO II ESTIMATION (Post-Architecture Model)")
    print(f"  Mode: {drivers.FLEX == 3.04 and 'Organic' or 'Custom'}")
    print("  " + "─" * 76)
    
    print(f"  {'Total Effort':<35} : {effort_pm:,.2f} Person-Months")
    print(f"  {'Estimated Schedule':<35} : {schedule_months:,.2f} Months")
    print(f"  {'Optimal Team Size':<35} : {avg_staff:,.1f} People")
    print(f"  {'Total Estimated Cost':<35} : {format_currency(total_cost)}")
    print("  " + "─" * 76)
    print(f"  *Based on Avg Salary {format_currency(salary)} and {overhead}x Overhead")
    print("═" * 80 + "\n")

def check_git_authors(path: str) -> Dict[str, Any]:
    """Basic Git analysis."""
    info = {'authors': 0, 'total_commits': 0, 'active_days': 0}
    if os.path.exists(os.path.join(path, '.git')):
        try:
            authors = subprocess.check_output(['git', 'shortlog', '-s', '-n'], cwd=path, stderr=subprocess.DEVNULL).decode('utf-8')
            info['authors'] = len(authors.strip().splitlines())
            commits = subprocess.check_output(['git', 'rev-list', '--count', 'HEAD'], cwd=path, stderr=subprocess.DEVNULL).decode('utf-8')
            info['total_commits'] = int(commits)
        except Exception as e:
            # print(f"Git analysis failed: {e}", file=sys.stderr)
            pass
    return info

def main():
    parser = argparse.ArgumentParser(description="Advanced SLOCCount & COCOMO II Estimator")
    parser.add_argument('paths', nargs='+', help="Directories or files to scan")
    parser.add_argument('--mode', choices=['organic', 'semidetached', 'embedded'], default='organic', help="Project mode for COCOMO estimation")
    parser.add_argument('--salary', type=float, default=123000.0, help="Average annual salary")
    parser.add_argument('--overhead', type=float, default=2.4, help="Corporate overhead multiplier")
    parser.add_argument('--format', choices=['text', 'json', 'csv'], default='text', help="Output format")
    parser.add_argument('--workers', type=int, default=os.cpu_count(), help="Number of parallel workers")
    
    args = parser.parse_args()
    
    start_time = time.time()
    
    # 1. Scan Files
    scanner = ProjectScanner(args.paths)
    files_to_scan = scanner.scan()
    
    # 2. Analyze Content (Parallel)
    analyzer = CodeAnalyzer(mode=args.mode, salary=args.salary, overhead=args.overhead)
    
    results = []
    # Using ProcessPool for CPU bound regex tasks
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(analyze_file_wrapper, (f[0], f[1], analyzer)): f for f in files_to_scan}
        for future in as_completed(futures):
            results.append(future.result())
            
    # 3. Aggregate
    total_sloc = 0
    total_files = 0
    lang_aggr = defaultdict(lambda: {'files': 0, 'sloc': 0, 'comments': 0, 'complexity': 0})
    
    for r in results:
        if not r.is_generated:
            total_sloc += r.sloc
            total_files += 1
            l_name = LANGUAGES[r.language].name
            lang_aggr[l_name]['files'] += 1
            lang_aggr[l_name]['sloc'] += r.sloc
            lang_aggr[l_name]['comments'] += r.comments
            lang_aggr[l_name]['complexity'] += r.complexity
            
    end_time = time.time()
    
    analysis_res = AnalysisResult(
        files=results,
        total_sloc=total_sloc,
        total_files=total_files,
        languages=dict(lang_aggr),
        duplicates=0, # TODO: re-implement hash check if needed
        ignored=0,
        duration=end_time - start_time,
        timestamp=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )
    
    # Git Info (just first path)
    git_info = check_git_authors(args.paths[0])
    analysis_res.git_info = git_info
    
    # 4. Output
    if args.format == 'json':
        out = asdict(analysis_res)
        print(json.dumps(out, indent=2, default=str))
    elif args.format == 'csv':
        writer = csv.writer(sys.stdout)
        writer.writerow(['Language', 'Files', 'SLOC', 'Comments', 'Complexity'])
        for l, s in lang_aggr.items():
            writer.writerow([l, s['files'], s['sloc'], s['comments'], s['complexity']])
    else:
        print_report(analysis_res, analyzer.drivers, args.salary, args.overhead, git_info)

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
