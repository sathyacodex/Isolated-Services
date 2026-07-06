from enum import Enum


class ValueType(str, Enum):
    EXCLUSIVE = "EXCLUSIVE"
    INCLUSIVE = "INCLUSIVE"

class DecimalPlaces(str, Enum):
    TENTH = "TENTH"
    HUNDEREDTH = "HUNDEREDTH"
    THOUSANDH = "THOUSANDH"
    ONES = "ONES"

class DiscountType(str, Enum):
    PRICE = "PRICE"
    PERCENTAGE = "PERCENTAGE"
    VARIABLE_PRICE = "VARIABLE_PRICE"
    VARIABLE_PERCENTAGE = "VARIABLE_PERCENTAGE"

class QuantityType(str, Enum):
    EXACT = "EXACT"
    MINIMUM = "MINIMUM"
    BUY_GET = "BUY_GET"

class CurrencyType(str, Enum):
    INR = "INR"
    USD = "USD"
    GHS = "GHS"
    

class DiscountValueType(str, Enum):
    INTRODUCTORY = "INTRODUCTORY"
    PROMOTIONAL = "PROMOTIONAL"
    COUPON = "COUPON"


class CustomAttributeType(str, Enum):
    TEXT = "TEXT"
    NUMBER = "NUMBER"
    SELECTION = "SELECTION"
    TOGGLE = "TOGGLE"
    MAP = "MAP"

class ModifierType(str, Enum):
    LIST = "LIST"
    TEXT = "TEXT"


class RefundMode(str, Enum):
    ORIGINAL = "ORIGINAL"
    EXCHANGE = "EXCHANGE"


class StockStatus(str, Enum):
    IN_STOCK = "IN_STOCK"
    OUT_OF_STOCK = "OUT_OF_STOCK"


class InventoryStatus(str, Enum):
    DRAFT = "DRAFT" 
    # APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CREATED = "CREATED"
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"


class CostType(str, Enum):
    SHIPPING = "SHIPPING"
    TAX = "TAX"
    PLATFORM_FEE = "PLATFORM_FEE"

