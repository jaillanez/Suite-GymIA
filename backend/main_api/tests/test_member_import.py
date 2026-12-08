"""Tests de member_import (sin base de datos).

Ejecutar desde backend/main_api:  .venv/bin/python -m unittest discover -s tests -v
"""
import io
import sys
import unittest
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from member_import import (  # noqa: E402
    ImportFileError,
    build_member_rows,
    parse_date,
    read_table,
    suggest_mapping,
    validate_mapping,
)

TODAY = date(2026, 12, 8)


def xlsx_bytes(rows):
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


class ReadTableTests(unittest.TestCase):
    def test_xlsx_skips_blank_rows_and_pads_short_rows(self):
        content = xlsx_bytes([[None, None], ['Nombre', 'DNI', 'Email'], ['Ana', 30111222], [None, None, None]])
        headers, rows = read_table('socios.xlsx', content)
        self.assertEqual(headers, ['Nombre', 'DNI', 'Email'])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][:2], ['Ana', 30111222])
        self.assertIsNone(rows[0][2])

    def test_csv_with_semicolon_and_latin1(self):
        content = 'Nombre;Teléfono\nJosé;351555\n'.encode('cp1252')
        headers, rows = read_table('socios.csv', content)
        self.assertEqual(headers, ['Nombre', 'Teléfono'])
        self.assertEqual(rows, [['José', '351555']])

    def test_rejects_xls_and_unknown_formats(self):
        with self.assertRaisesRegex(ImportFileError, '.xlsx'):
            read_table('viejo.xls', b'')
        with self.assertRaises(ImportFileError):
            read_table('socios.pdf', b'')

    def test_rejects_header_only(self):
        with self.assertRaisesRegex(ImportFileError, 'ninguna fila'):
            read_table('socios.csv', b'Nombre,DNI\n')


class MappingTests(unittest.TestCase):
    def test_suggests_by_normalized_header(self):
        headers = ['Apellido', 'Nombre', 'Nro. de Documento', 'E-mail', 'Teléfono', 'Vencimiento', 'Apto médico']
        mapping = suggest_mapping(headers)
        self.assertEqual(mapping['last_name'], 0)
        self.assertEqual(mapping['name'], 1)
        self.assertEqual(mapping['dni'], 2)
        self.assertEqual(mapping['email'], 3)
        self.assertEqual(mapping['phone'], 4)
        self.assertEqual(mapping['plan_end_date'], 5)
        self.assertEqual(mapping['medical_certificate_until'], 6)
        self.assertIsNone(mapping['notes'])

    def test_validate_requires_name_and_rejects_reused_column(self):
        with self.assertRaisesRegex(ImportFileError, 'Nombre'):
            validate_mapping({'dni': 0}, 2)
        with self.assertRaisesRegex(ImportFileError, 'misma columna'):
            validate_mapping({'name': 0, 'last_name': '0'}, 2)
        with self.assertRaisesRegex(ImportFileError, 'fuera de rango'):
            validate_mapping({'name': 5}, 2)
        self.assertEqual(validate_mapping({'name': '1', 'dni': ''}, 2)['name'], 1)


class ParseDateTests(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(parse_date('05/03/1990'), date(1990, 3, 5))
        self.assertEqual(parse_date('5-3-90'), date(1990, 3, 5))
        self.assertEqual(parse_date('1990-03-05'), date(1990, 3, 5))
        self.assertEqual(parse_date(datetime(2026, 1, 2, 10, 30)), date(2026, 1, 2))
        self.assertEqual(parse_date(45658), date(2025, 1, 1))  # número de serie de Excel
        self.assertIsNone(parse_date(''))
        with self.assertRaises(ValueError):
            parse_date('mañana')


class BuildMemberRowsTests(unittest.TestCase):
    MAPPING = {'name': 0, 'last_name': None, 'dni': 1, 'email': 2, 'phone': None, 'birth_date': None,
               'plan': None, 'plan_end_date': 3, 'membership_start': None,
               'medical_certificate_until': None, 'notes': None}

    def test_normalizes_and_flags(self):
        rows = [
            ['Pérez, Juan', '30.111.222', 'JUAN@MAIL.COM', '01/01/2026'],
            ['Ana', 30111222.0, 'ana@mail', '31/12/2026'],
            ['', '28999888', None, None],
            ['Sin datos', None, None, 'pronto'],
        ]
        result = build_member_rows(rows, self.MAPPING, today=TODAY)

        juan, ana, empty, no_ids = result
        self.assertTrue(juan.is_valid)
        self.assertEqual((juan.data['name'], juan.data['last_name']), ('Juan', 'Pérez'))
        self.assertEqual(juan.data['dni'], '30111222')
        self.assertEqual(juan.data['email'], 'juan@mail.com')
        self.assertEqual(juan.data['plan_status'], 'inactive')  # venció antes de hoy

        self.assertIn('DNI repetido', ' '.join(ana.errors))
        self.assertIsNone(ana.data['email'])
        self.assertIn('Email inválido', ' '.join(ana.warnings))

        self.assertIn('Falta el nombre.', empty.errors)

        self.assertTrue(no_ids.is_valid)
        self.assertIsNone(no_ids.data['plan_end_date'])
        self.assertEqual(no_ids.data['plan_status'], 'active')
        self.assertTrue(any('no es una fecha' in w for w in no_ids.warnings))
        self.assertTrue(any('Sin DNI ni email' in w for w in no_ids.warnings))

    def test_row_numbers_match_spreadsheet(self):
        result = build_member_rows([['A', None, None, None], ['B', None, None, None]], self.MAPPING, today=TODAY)
        self.assertEqual([m.row_number for m in result], [2, 3])


if __name__ == '__main__':
    unittest.main()
