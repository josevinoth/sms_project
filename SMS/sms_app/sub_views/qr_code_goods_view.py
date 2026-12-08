from ..models import Warehouse_goods_info
from django.shortcuts import render
import qrcode
import qrcode.image.svg
from io import BytesIO

def qr_code_goods(request,goods_qr_id):
    first_name = request.session.get('first_name')
    goods = Warehouse_goods_info.objects.get(pk=goods_qr_id)
    qr_id_goods = str(goods.wh_qr_rand_num or goods.id)
    factory_goods = qrcode.image.svg.SvgPathImage
    img = qrcode.make(qr_id_goods, image_factory=factory_goods, box_size=12)
    stream = BytesIO()
    img.save(stream)
    svg_str = stream.getvalue().decode('utf-8')
    if svg_str.startswith('<?xml'):
        svg_str = svg_str.split('?>', 1)[-1].strip()
    context= {'svg': svg_str,
              'Invoice_Number': goods.wh_goods_invoice,
              'Stock_Number': goods.wh_qr_rand_num,
              'Package_Type': goods.wh_goods_package_type,
              'Area': goods.wh_goods_area,
              'Volume': goods.wh_goods_volume_weight,
              'UOM': goods.wh_uom,
              'L': goods.wh_goods_length,
              'W': goods.wh_goods_width,
              'H': goods.wh_goods_height,
              'first_name': first_name
              }

    return render(request, "asset_mgt_app/goods_qr_code.html", context=context)
