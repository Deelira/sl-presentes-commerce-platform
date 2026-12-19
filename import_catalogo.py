"""Importa/atualiza o catálogo da SL Presentes a partir de catalogo/produtos.json.

Uso:
    python import_catalogo.py
    python import_catalogo.py --reset-stock

Por padrão, produtos já existentes têm nome, descrição, preço, imagem,
categoria, fornecedor e status atualizados, mas o estoque atual é preservado.
Use --reset-stock apenas quando quiser voltar todos ao estoque do arquivo.

Produtos fora do arquivo (como os antigos produtos de exemplo) são
desativados e removidos das categorias da vitrine, deixando apenas o
catálogo importado, separado por categoria.
"""

import argparse
import json
from pathlib import Path

from app import create_app
from models import db
from models.category import Category
from models.product import Product
from models.supplier import Supplier
from utils.helpers import slugify

BASE_DIR = Path(__file__).resolve().parent
CATALOG_PATH = BASE_DIR / "catalogo" / "produtos.json"


def get_or_create_category(name):
    slug = slugify(name)
    category = Category.query.filter_by(slug=slug).first()
    if category is None:
        category = Category(name=name, slug=slug)
        db.session.add(category)
        db.session.flush()
    return category


def get_or_create_supplier(name):
    supplier = Supplier.query.filter_by(name=name).first()
    if supplier is None:
        supplier = Supplier(name=name, notes="Marca/fornecedor do catálogo SL Presentes.")
        db.session.add(supplier)
        db.session.flush()
    return supplier


def cleanup_outside_catalog(products):
    """Desativa produtos fora do catálogo e remove categorias que não são dele."""
    catalog_skus = {item["sku"] for item in products}
    catalog_category_slugs = {slugify(item["category"]) for item in products}

    deactivated = 0
    for product in Product.query.all():
        if product.sku in catalog_skus:
            continue
        product.is_active = False
        product.is_featured = False
        product.category_id = None
        if product.sku.startswith("EX-") or product.name.startswith("[Exemplo]"):
            product.supplier_id = None
        deactivated += 1
    db.session.flush()

    removed_categories = 0
    for category in Category.query.all():
        if category.slug not in catalog_category_slugs:
            db.session.delete(category)
            removed_categories += 1

    marker = Supplier.query.filter_by(name="Exemplos de demonstração (remover)").first()
    if marker is not None and not Product.query.filter_by(supplier_id=marker.id).first():
        db.session.delete(marker)

    return deactivated, removed_categories


def import_catalog(reset_stock=False):
    """Importa o catálogo dentro de um contexto Flask já ativo."""
    data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    products = data["products"]

    db.create_all()
    created = 0
    updated = 0

    for item in products:
        category = get_or_create_category(item["category"])
        supplier = get_or_create_supplier(item["brand"])

        product = Product.query.filter_by(sku=item["sku"]).first()
        if product is None:
            product = Product(sku=item["sku"], name=item["name"], slug=slugify(item["name"]), price=item["price"], stock=item.get("stock", 1))
            db.session.add(product)
            created += 1
        else:
            updated += 1
            if reset_stock:
                product.stock = item.get("stock", 1)

        product.name = item["name"]
        slug = slugify(item["name"])
        with db.session.no_autoflush:
            slug_owner = Product.query.filter_by(slug=slug).first()
        if slug_owner is not None and slug_owner.sku != item["sku"]:
            slug = f"{slug}-{slugify(item['sku'])}"
        product.slug = slug
        product.description = item.get("description", "")
        product.price = item["price"]
        product.image_url = item.get("image_url")
        product.is_active = bool(item.get("is_active", True))
        product.is_featured = bool(item.get("is_featured", False))
        product.fulfillment_type = item.get("fulfillment_type", "estoque")
        product.category_id = category.id
        product.supplier_id = supplier.id

    deactivated, removed_categories = cleanup_outside_catalog(products)
    db.session.commit()

    active = sum(1 for item in products if item.get("is_active", True))
    result = {
        "created": created,
        "updated": updated,
        "active": active,
        "inactive": len(products) - active,
        "deactivated": deactivated,
        "removed_categories": removed_categories,
    }
    print(
        f"Catálogo importado: {created} criados, {updated} atualizados, "
        f"{active} ativos e {len(products) - active} inativos. "
        f"Fora do catálogo: {deactivated} produtos desativados e "
        f"{removed_categories} categorias removidas."
    )
    return result


def main():
    parser = argparse.ArgumentParser(description="Importa o catálogo da SL Presentes.")
    parser.add_argument(
        "--reset-stock",
        action="store_true",
        help="Redefine o estoque dos produtos existentes para o valor do arquivo.",
    )
    args = parser.parse_args()
    app = create_app()
    with app.app_context():
        import_catalog(reset_stock=args.reset_stock)


if __name__ == "__main__":
    main()
