function printShoppingList(shop_id){
  console.log(shop_id);
  var sTable = document.getElementById('shop_'+shop_id).innerHTML;
  shop = document.getElementById('shop_'+shop_id).getElementsByTagName("input")[0].value

  var style = "<style>";
  style = style + "input, button, select {display: none !important}";
  style = style + "#shopping_list_settings_"+shop_id+" {display: none !important}";
  style = style + "#addProdForm_"+shop_id+" {display: none !important}";
  style = style + ".todo-completed {display: none !important}";
  style = style + "a {text-decoration: none; color: black}";
  style = style + ".shop_name {display: block; font-weight: bold; margin-bottom: 8px; text-decoration: underline}";
  style = style + "ul {list-style-type: disc; padding-left: 20px; margin: 0;}";
  style = style + "li.shop-item-row {display: list-item !important; list-style-type: circle; padding: 2px 0;}";
  style = style + ".shop-item-main, .shop-item-meta {display: inline !important;}";
  style = style + ".shop-item-meta::before {content: ' — ';}";
  style = style + "</style>";

  var win = window.open('', '', 'height=1280,width=768');

  win.document.write('<html><head>');
  win.document.write('<title>Lista zakupów</title>');
  win.document.write(style);
  win.document.write('</head>');
  win.document.write('<body>');
  win.document.write('<span class="shop_name">' + shop + '</span>');
  win.document.write('<ul>' + sTable + '</ul>');
  win.document.write('</body></html>');

  win.document.close();
  win.print();
}

function printAllShoppingLists(){
  var sTable = document.getElementsByClassName('shoppingList');

  var style = "<style>";
  style = style + "input, button, select {display: none !important}";
  style = style + ".addProdForm {display: none !important}";
  style = style + ".todo-completed {display: none !important}";
  style = style + "a {text-decoration: none; color: black}";
  style = style + "ul.print-list {float: left; padding: 10px 24px 10px 36px; list-style-type: circle; margin: 0;}";
  style = style + "li.shop-item-row {display: list-item !important; list-style-type: circle; padding: 2px 0;}";
  style = style + ".shop-item-main, .shop-item-meta {display: inline !important;}";
  style = style + ".shop-item-meta::before {content: ' — ';}";
  style = style + ".shop_name {list-style-type: none; font-weight: bold; margin-bottom: 6px; margin-left: -16px; text-decoration: underline}";
  style = style + "</style>";

  var win = window.open('', '', 'height=1280,width=768');

  win.document.write('<html><head>');
  win.document.write('<title>Listy zakupów</title>');
  win.document.write(style);
  win.document.write('</head>');
  win.document.write('<body>');
  for(var i=0;i<sTable.length;i++){
    shop = sTable[i].getElementsByTagName("input")[0].value
    win.document.write('<ul class="print-list">');
    win.document.write('<li class="shop_name">' + shop + '</li>');
    win.document.write(sTable[i].innerHTML);
    win.document.write('</ul>');
  }

  win.document.write('</body></html>');
  win.document.close();
  win.print();
}