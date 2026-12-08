"""ISBN validation without catalogue requests."""

import re


def canonical_isbn(value: str) -> str:
    """Validate an ISBN and return its equivalent ISBN-13."""
    if not isinstance(value, str):
        raise ValueError('ISBN must be text.')
    isbn = re.sub(r'[\s-]', '', value).upper()
    if re.fullmatch(r'[0-9]{9}[0-9X]', isbn):
        digits = [int(c) if c != 'X' else 10 for c in isbn]
        if sum((10 - i) * digit for i, digit in enumerate(digits)) % 11:
            raise ValueError('Invalid ISBN-10 check digit.')
        stem = f'978{isbn[:9]}'
        check = (
            -sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(stem))
        ) % 10
        return f'{stem}{check}'
    if re.fullmatch(r'97[89][0-9]{10}', isbn):
        if sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(isbn)) % 10:
            raise ValueError('Invalid ISBN-13 check digit.')
        return isbn
    raise ValueError('Enter an ISBN-10 or an ISBN-13 beginning with 978 or 979.')
