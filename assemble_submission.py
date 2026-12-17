"""Assemble clean final submission bundle strictly on E: drive matching course specifications."""

from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent
SUB_ROOT = ROOT / "最终提交包" / "学号_姓名_某区域温湿压数据发布订阅及分析处理系统"


def ignore_junk(dirpath, names):
    return [n for n in names if n in ("__pycache__", ".pytest_cache", "mosquitto_runtime.conf") or n.endswith(".pyc")]


def main():
    if SUB_ROOT.exists():
        shutil.rmtree(SUB_ROOT)
    SUB_ROOT.mkdir(parents=True, exist_ok=True)

    # 1. Readme.txt in root
    shutil.copy2(ROOT / "docs" / "Readme.txt", SUB_ROOT / "Readme.txt")

    # 2. 文档资料/
    docs_dst = SUB_ROOT / "文档资料"
    docs_dst.mkdir(parents=True, exist_ok=True)
    for fn in [
        "项目需求与设计及软件说明文档.docx",
        "项目需求与设计及软件说明文档.md",
        "答辩现场演示指南.md",
    ]:
        shutil.copy2(ROOT / "docs" / fn, docs_dst / fn)

    # 3. 源代码/
    src_dst = SUB_ROOT / "源代码"
    src_dst.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / "src", src_dst / "src", ignore=ignore_junk)
    shutil.copytree(ROOT / "data", src_dst / "data", ignore=ignore_junk)
    shutil.copytree(ROOT / "tests", src_dst / "tests", ignore=ignore_junk)
    for fn in [
        "run_broker.py",
        "run_publisher.py",
        "run_subscriber.py",
        "run_analysis.py",
        "requirements.txt",
        "build_executables.py",
        "generate_docs.py",
    ]:
        shutil.copy2(ROOT / fn, src_dst / fn)

    # 4. 可执行文件/
    exe_dst = SUB_ROOT / "可执行文件"
    shutil.copytree(ROOT / "dist_release" / "可执行文件", exe_dst, ignore=ignore_junk)

    # Ensure storage inside submission starts clean (empty directory, no bloated test DB)
    st_dir = exe_dst / "storage"
    if st_dir.exists():
        shutil.rmtree(st_dir)
    st_dir.mkdir(parents=True, exist_ok=True)

    # Compute total size
    total_bytes = sum(p.stat().st_size for p in SUB_ROOT.rglob("*") if p.is_file())
    print(f"[OK] Assembled submission bundle at: {SUB_ROOT}")
    print(f"[OK] Total uncompressed bundle size: {total_bytes / (1024 * 1024):.2f} MB")


if __name__ == "__main__":
    main()
