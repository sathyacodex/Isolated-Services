import ast
from pathlib import Path
import subprocess
import tempfile
import os
from PyPDF2 import PdfMerger
import shutil
import subprocess
import sys

# ---------------- ENUM PARSER ----------------


class EnumParser(ast.NodeVisitor):
    def __init__(self):
        self.enums = {}

    def visit_ClassDef(self, node):
        bases = [b.id for b in node.bases if isinstance(b, ast.Name)]

        if "Enum" in bases:
            members = []
            for stmt in node.body:
                if isinstance(stmt, ast.Assign):
                    members.append(stmt.targets[0].id)

            self.enums[node.name] = members


# ---------------- MODEL PARSER ----------------


class ModelParser(ast.NodeVisitor):
    def __init__(self, enums):
        self.models = {}
        self.enums = enums
        self.enum_links = []
        self.model_links = []  # Will store (src_model, dst_model, rel_type, field_name)

    def visit_ClassDef(self, node):
        model_name = node.name
        columns = []

        for stmt in node.body:

            # Column parsing
            if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Call):
                func = self._get_name(
                    stmt.value.func
                )  # Fixed: using _get_name consistently
                field = stmt.targets[0].id

                if func == "Column":
                    col_type = self._extract_type(stmt.value, model_name, field)
                    columns.append((field, col_type))

                # relationship parsing with more detail
                if func == "relationship":
                    target = self._extract_relationship(
                        stmt.value
                    )  # Fixed: using correct method name
                    if target:
                        # Store relationship with field name (src, dst, rel_type, field)
                        self.model_links.append((model_name, target, "has_many", field))

        # skip base/helper classes
        if columns:
            self.models[model_name] = columns

    def _get_name(self, node):  # Fixed: consistent method name
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        return None

    def _extract_type(self, call, model, field):
        if not call.args:
            return "Unknown"

        arg = call.args[0]

        # ENUM
        if isinstance(arg, ast.Call):
            type_name = self._get_name(arg.func)
            if arg.args and isinstance(arg.args[0], ast.Name):
                enum = arg.args[0].id
                if enum in self.enums:
                    self.enum_links.append((model, enum))
                    return enum
            return type_name or "Unknown"

        # ForeignKey
        if isinstance(arg, ast.Call) and self._get_name(arg.func) == "ForeignKey":
            self._extract_fk(arg, model, field)
            return "FK"

        # simple types
        if isinstance(arg, ast.Name):
            return arg.id

        if isinstance(arg, ast.Attribute):
            return arg.attr

        return "Unknown"

    def _extract_fk(self, call, model_name, field_name):
        """Extract foreign key information"""
        if not call.args:
            return

        val = call.args[0]

        if isinstance(val, ast.Constant) and isinstance(val.value, str):
            try:
                table, column = val.value.split(".")
                target_model = self._snake_to_pascal(table)
                # Store FK as a relationship
                self.model_links.append(
                    (model_name, target_model, "belongs_to", field_name)
                )
            except ValueError:
                # Handle case where split doesn't produce 2 parts
                pass

    def _extract_relationship(self, call):  # Fixed: renamed from _relationship
        """Extract relationship target"""
        if not call.args:
            return None

        arg = call.args[0]

        if isinstance(arg, ast.Constant):
            return arg.value

        if isinstance(arg, ast.Name):
            return arg.id

        return None

    def _snake_to_pascal(self, name):
        """Convert snake_case to PascalCase"""
        return "".join(x.capitalize() for x in name.split("_"))


# ---------------- MERMAID GENERATOR ----------------


def generate_mermaid(service, models, enums, enum_links, model_links):
    pretty_service = service.replace("-", " ").title()

    lines = [
        "---",
        f"title: {pretty_service}",
        "displayMode: compact",
        "config:",
        "    theme: neutral",
        "    er:",
        "        layoutDirection: TB",
        "        diagramPadding: 30",
        "        nodeSpacing: 70",
        "        rankSpacing: 90",
        "        useMaxWidth: true",
        "    layout: elk",
        "    elk:",
        "        mergeEdges: true",
        "        nodePlacementStrategy: LINEAR_SEGMENTS",
        "    look: handDrawn",
        "---",
        f"%% SERVICE: {service}",
        "erDiagram",
    ]

    # Models
    for model, fields in models.items():
        lines.append(f"    {model} {{")
        for name, typ in fields:
            lines.append(f"        {typ} {name}")
        lines.append("    }")

    # Enums
    for enum, members in enums.items():
        lines.append(f"    {enum} {{")
        for m in members:
            lines.append(f"        string {m}")
        lines.append("    }")

    # Track processed enum links to avoid duplicates
    processed_enums = set()

    # Process enum relationships with field information
    for model, enum in enum_links:
        if (model, enum) not in processed_enums:
            # Find which field in the model uses this enum
            fields = models.get(model, [])
            for field_name, field_type in fields:
                if field_type == enum:
                    lines.append(f'    {model} ||--|| {enum} : "{field_name}"')
                    break
            else:
                # If no specific field found, just show the enum relationship
                lines.append(f'    {model} ||--|| {enum} : "uses"')

            processed_enums.add((model, enum))

    # Process model relationships with field information
    for rel in model_links:
        if len(rel) == 4:  # New format: (src, dst, rel_type, field)
            src, dst, rel_type, field = rel
            if rel_type == "belongs_to":
                lines.append(f'    {src} }}o--|| {dst} : "{field}"')
            else:  # has_many
                lines.append(f'    {src} ||--o{{ {dst} : "{field}"')
        else:  # Old format: (src, dst) - shouldn't happen now
            src, dst = rel
            lines.append(f'    {src} ||--o{{ {dst} : "has_many"')

    return "\n".join(lines)


# ---------------- SERVICE PIPELINE ----------------


def parse_service(service_path):
    enum_file = service_path / "app/models_enum.py"
    model_file = service_path / "app/models.py"

    if not model_file.exists():
        print(f"⚠️  No models.py found in {service_path.name}")
        return

    enum_parser = EnumParser()
    if enum_file.exists():
        enum_parser.visit(ast.parse(enum_file.read_text()))
        print(f"  Found {len(enum_parser.enums)} enums in {service_path.name}")
    else:
        print(f"  No enums file found in {service_path.name}")

    model_parser = ModelParser(enum_parser.enums)
    model_parser.visit(ast.parse(model_file.read_text()))
    print(f"  Found {len(model_parser.models)} models in {service_path.name}")
    print(f"  Found {len(model_parser.enum_links)} enum links")
    print(f"  Found {len(model_parser.model_links)} model relationships")

    diagram = generate_mermaid(
        service_path.name,
        model_parser.models,
        enum_parser.enums,
        model_parser.enum_links,
        model_parser.model_links,
    )

    out = Path(f"{service_path}/{service_path.name}_schema.mmd")
    out.write_text(diagram)

    print(f"✅ {service_path.name} diagram generated ({out})")


# ---------------- PDF GENERATION ----------------


def find_mmdc():
    """
    Robust cross-platform detection of Mermaid CLI.
    Works reliably on Windows + npm global installs.
    """

    # 1️⃣ Direct lookup (fast path)
    for name in ("mmdc", "mmdc.cmd", "mmdc.ps1"):
        path = shutil.which(name)
        if path:
            return [path]

    # 2️⃣ Windows fallback via `where`
    if sys.platform.startswith("win"):
        try:
            result = subprocess.run(
                ["where", "mmdc"],
                capture_output=True,
                text=True,
                check=True,
            )
            first = result.stdout.strip().splitlines()[0]
            return [first]
        except Exception:
            pass

    # 3️⃣ npx fallback (always works if node installed)
    if shutil.which("npx"):
        return ["npx", "-y", "@mermaid-js/mermaid-cli"]

    return None


def generate_combined_pdf():
    """Generate a single PDF containing all service diagrams"""
    print("\n📄 Generating combined PDF of all diagrams...")

    # Find all generated .mmd files
    mmd_files = list(BASE.glob("*/*_schema.mmd"))

    if not mmd_files:
        print("⚠️  No diagram files found to convert")
        return

    print(f"Found {len(mmd_files)} diagram files")

    # Create temp directory for intermediate PDFs
    with tempfile.TemporaryDirectory() as temp_dir:
        temp_path = Path(temp_dir)
        pdf_files = []

        # Convert each .mmd to PDF using mmdc (mermaid-cli)
        for mmd_file in mmd_files:
            output_pdf = temp_path / f"{mmd_file.stem}.pdf"

            try:
                # Check if mmdc is installed
                # subprocess.run(
                #     ["mmdc", "-i", str(mmd_file), "-o", str(output_pdf), "-b", "white"],
                #     check=True,
                #     capture_output=True,
                #     text=True
                # )
                mmdc_cmd = find_mmdc()

                if not mmdc_cmd:
                    print("\n❌ mermaid-cli (mmdc) not found in PATH.")
                    print("Try one of the following:")
                    print("  npm install -g @mermaid-js/mermaid-cli")
                    print("  OR restart your terminal")
                    print("  OR ensure npm global bin is in PATH")
                    return

                try:
                    if mmdc_cmd == "npx mmdc":
                        cmd = [
                            "npx",
                            "-y",
                            "@mermaid-js/mermaid-cli",
                            "-i",
                            str(mmd_file),
                            "-o",
                            str(output_pdf),
                            "-b",
                            "white",
                        ]
                    else:
                        cmd = mmdc_cmd + [
                            "-i",
                            str(mmd_file),
                            "-o",
                            str(output_pdf),
                            "-b",
                            "white",
                        ]

                    subprocess.run(cmd, check=True, capture_output=True, text=True)

                    pdf_files.append(output_pdf)
                    print(f"  ✅ Converted: {mmd_file.name} -> PDF")
                except subprocess.CalledProcessError as e:
                    print(f"  ❌ Failed to convert {mmd_file.name}: {e.stderr}")
            except FileNotFoundError:
                print("\n❌ mermaid-cli (mmdc) not found. Please install it:")
                print("   npm install -g @mermaid-js/mermaid-cli")
                return

        if not pdf_files:
            print("❌ No PDF files were generated")
            return

        # Merge all PDFs into one
        merger = PdfMerger()
        for pdf_file in sorted(pdf_files):  # Sort for consistent ordering
            merger.append(str(pdf_file))

        # Save the combined PDF in root folder
        output_pdf = Path("all_service_schemas.pdf")
        merger.write(str(output_pdf))
        merger.close()

        print(f"\n✅ Combined PDF generated: {output_pdf.absolute()}")
        print(f"   Contains {len(pdf_files)} service diagrams")


# ---------------- RUN ----------------

BASE = Path("isolated-services")

print("🔍 Scanning for services...")
found_services = [s for s in BASE.iterdir() if s.is_dir()]
print(f"Found {len(found_services)} service directories\n")

for service in found_services:
    print(f"📦 Processing: {service.name}")
    parse_service(service)
    print()

print("🎯 All service diagrams generated successfully!")

generate_combined_pdf()
