from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("menu", "0005_scoped_order_fk_targets"),
        ("orders", "0004_order_cafe_order_orders_orde_cafe_id_471924_idx"),
        ("users", "0004_scoped_order_fk_targets"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                ALTER TABLE orders_order ADD CONSTRAINT order_table_same_cafe
                    FOREIGN KEY (cafe_id, table_id) REFERENCES menu_table (cafe_id, id);
                ALTER TABLE orders_order ADD CONSTRAINT order_guest_same_cafe
                    FOREIGN KEY (cafe_id, guest_customer_id) REFERENCES users_guestcustomer (cafe_id, id);

                DO $$
                BEGIN
                    IF EXISTS (
                        SELECT 1 FROM orders_orderitem line
                        JOIN orders_order placed ON placed.id = line.order_id
                        JOIN menu_menuitem item ON item.id = line.menu_item_id
                        JOIN menu_category category ON category.id = item.category_id
                        WHERE placed.cafe_id <> category.cafe_id
                    ) THEN
                        RAISE EXCEPTION 'An existing order item references another cafe';
                    END IF;
                END;
                $$;

                CREATE FUNCTION check_order_item_cafe() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN
                    IF NOT EXISTS (
                        SELECT 1 FROM orders_order placed
                        JOIN menu_menuitem item ON item.id = NEW.menu_item_id
                        JOIN menu_category category ON category.id = item.category_id
                        WHERE placed.id = NEW.order_id AND placed.cafe_id = category.cafe_id
                    ) THEN
                        RAISE EXCEPTION 'An order item must belong to the same cafe as its order'
                            USING ERRCODE = '23514', CONSTRAINT = 'order_item_same_cafe';
                    END IF;
                    RETURN NEW;
                END;
                $$;

                CREATE TRIGGER order_item_same_cafe
                    BEFORE INSERT OR UPDATE OF order_id, menu_item_id ON orders_orderitem
                    FOR EACH ROW EXECUTE FUNCTION check_order_item_cafe();
            """,
            reverse_sql="""
                DROP TRIGGER order_item_same_cafe ON orders_orderitem;
                DROP FUNCTION check_order_item_cafe();
                ALTER TABLE orders_order DROP CONSTRAINT order_guest_same_cafe;
                ALTER TABLE orders_order DROP CONSTRAINT order_table_same_cafe;
            """,
        )
    ]
