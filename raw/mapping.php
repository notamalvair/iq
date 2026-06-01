<?php
// Маппинг полей: ключ в вашем массиве => куда в WooCommerce
define('WC_PRODUCT_MAPPING', [
    // Основные поля
    'title'       => 'name',
    'name'        => 'name',
    'Название'    => 'name',
    
    // Описания (с флагами)
    'description'      => ['field' => 'description', 'flag' => 'html'],
    'Описание'         => ['field' => 'description', 'flag' => 'html'],
    'full_description' => ['field' => 'description', 'flag' => 'html'],
    
    'short_description' => ['field' => 'short_description', 'flag' => 'text'],
    'Кратко'            => ['field' => 'short_description', 'flag' => 'text'],
    
    // Цены
    'price'         => 'regular_price',
    'Цена'          => 'regular_price',
    'regular_price' => 'regular_price',
    
    'sale_price'      => 'sale_price',
    'Цена_скидка'     => 'sale_price',
    
    // Артикул и склад
    'sku'      => 'sku',
    'Артикул'  => 'sku',
    'SKU'      => 'sku',
    
    'stock'        => 'stock_quantity',
    'Количество'   => 'stock_quantity',
    'Остаток'      => 'stock_quantity',
    
    // Категории (с флагом иерархии)
    'category'    => ['field' => 'categories', 'flag' => 'hierarchy', 'separator' => '>'],
    'Категория'   => ['field' => 'categories', 'flag' => 'hierarchy', 'separator' => '>'],
    'categories'  => ['field' => 'categories', 'flag' => 'multiple', 'separator' => ','],
    
    // Изображения
    'image'       => ['field' => 'image', 'flag' => 'url'],
    'Изображение' => ['field' => 'image', 'flag' => 'url'],
    'photo'       => ['field' => 'image', 'flag' => 'url'],
    
    'gallery'     => ['field' => 'gallery', 'flag' => 'url_list', 'separator' => ','],
    'Галерея'     => ['field' => 'gallery', 'flag' => 'url_list', 'separator' => ','],
    
    // Характеристики/Атрибуты (с флагом attributes)
    'attributes'     => ['field' => 'attributes', 'flag' => 'attributes'],
    'Характеристики' => ['field' => 'attributes', 'flag' => 'attributes'],
    'specs'          => ['field' => 'attributes', 'flag' => 'attributes'],
    
    // Мета-поля (произвольные)
    'meta'      => ['field' => 'meta', 'flag' => 'meta'],
    'Мета'      => ['field' => 'meta', 'flag' => 'meta'],
    
    // Теги
    'tags' => ['field' => 'tags', 'flag' => 'list', 'separator' => ','],
    'Теги' => ['field' => 'tags', 'flag' => 'list', 'separator' => ','],
    
    // Статус
    'status'   => 'status',
    'Статус'   => 'status',
    
    // Вес и размеры
    'weight' => 'weight',
    'Вес'    => 'weight',
    'length' => 'length',
    'width'  => 'width',
    'height' => 'height',
]);