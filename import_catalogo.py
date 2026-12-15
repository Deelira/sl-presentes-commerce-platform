"""Importa/atualiza o catálogo da SL Presentes a partir de catalogo/produtos.json.

Uso:
    python import_catalogo.py
    python import_catalogo.py --reset-stock

Por padrão, produtos já existentes têm nome, descrição, preço, imagem,
categoria, fornecedor e status atualizados, mas o estoque atual é preservado.
Use --reset-stock apenas quando quiser voltar todos ao estoque do arquivo.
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


def main():
    parser = argparse.ArgumentParser(description="Importa o catálogo da SL Presentes.")
    parser.add_argument(
        "--reset-stock",
        action="store_true",
        help="Redefine o estoque dos produtos existentes para o valor do arquivo.",
    )
    args = parser.parse_args()

    data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    products = data["products"]

    app = create_app()
    with app.app_context():
        db.create_all()
        created = 0
        updated = 0

        for item in products:
            category = get_or_create_category(item["category"])
            supplier = get_or_create_supplier(item["brand"])

            product = Product.query.filter_by(sku=item["sku"]).first()
            if product is None:
                product = Product(sku=item["sku"], stock=item.get("stock", 1))
                db.session.add(product)
                created += 1
            else:
                updated += 1
                if args.reset_stock:
                    product.stock = item.get("stock", 1)

            product.name = item["name"]
            product.slug = slugify(item["name"])
            product.description = item.get("description", "")
            product.price = item["price"]
            product.image_url = item.get("image_url")
            product.is_active = bool(item.get("is_active", True))
            product.is_featured = bool(item.get("is_featured", False))
            product.category_id = category.id
            product.supplier_id = supplier.id

        db.session.commit()
        active = sum(1 for item in products if item.get("is_active", True))
        print(
            f"Catálogo importado: {created} criados, {updated} atualizados, "
            f"{active} ativos e {len(products) - active} inativos."
        )


if __name__ == "__main__":
    main()
