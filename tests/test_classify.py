"""Titles and phrases below are from real postings that were once misjudged."""
import unittest

from tracker.classify import facts, field_of, in_india, is_phd, level_of, maybe_relevant, min_years


def verdict(title, text=""):
    field = field_of(title, text=text)
    return field and level_of(title, facts(text))


class Location(unittest.TestCase):
    def test_india(self):
        for yes in ("Bangalore", "NOIDA", "IND-Bangalore Electronic City", "Gift City", "Remote - India"):
            self.assertTrue(in_india(yes), yes)
        for no in ("Indianapolis, Indiana", "Hyderabad, Pakistan", "", None):
            self.assertFalse(in_india(no), no)


class Titles(unittest.TestCase):
    def test_kept(self):
        for title, field, level in [
            ("SDE I Intern, Amazon University Talent Acquisition", "SWE", "intern"),
            ("Software Dev Engineer I, Amazon University Talent Acquisition", "SWE", "newgrad"),
            ("Applied Scientist I, Prime Video Experiences Technology", "AI/ML", "newgrad"),
            ("2027 Campus Hire_Engineer_SW", "SWE", "newgrad"),
            ("2027 Campus Hire_ Sr. System Engineer", "Systems", "newgrad"),
            ("2027 Intern - Research PhD Intern", "AI/ML", "intern"),
            ("Quant Researcher - 2027 Batch", "Quant", "newgrad"),
            ("Pre-Doctoral Researcher, University Graduate, 2027 Starts (Fixed-Term Contract)", "AI/ML", "newgrad"),
            ("Software Engineer, C++ Low Latency, New Grad", "SWE", "newgrad"),
            ("Member of Technical Staff - New Grad", "SWE", "newgrad"),
            ("Data Engineer", "Data", "unstated"),
            ("Member/Senior Member, Data Engineer (Data Extraction)", "Data", "unstated"),
            ("2027 Graduate - Systems Engineer", "Systems", "newgrad"),
        ]:
            self.assertTrue(maybe_relevant(title), title)
            self.assertEqual((field_of(title), level_of(title, {})), (field, level), title)

    def test_dropped(self):
        for title in ("Talent Acquisition Intern - IT Recruitment", "2027 Campus Hire_ Associate Engineer_ HW",
                      "Reference Data Management Representative", "Product Management Intern", "Senior Software Engineer",
                      "Software Development Engineer II, FinTech", "Staff Applied Scientist I", "Software Engineer 2",
                      "Software Engineer - Python/Go - 5 to 8 yrs - BLR", "Associate Director, Data Science",
                      "Corporate Analytics & Portfolio Management, Analyst", "Associate Engineer - DFT", "Senior Member, Tech (Comply Tech) - Frontend"):
            self.assertIsNone(verdict(title), title)

    def test_generic_title_uses_description(self):
        self.assertEqual(verdict("Associate Engineer", "Software Engineer on our team. Python and C++ needed."), "newgrad")
        self.assertIsNone(verdict("Associate Engineer", "Circuit layout."))

    def test_phd(self):
        self.assertTrue(is_phd("Software Engineering PhD Intern, Summer 2027"))
        self.assertFalse(is_phd("Pre-Doctoral Researcher"))


class Years(unittest.TestCase):
    def test_years(self):
        for text, want in [
            ("Bachelors + 7 years of related experience OR Masters + 4 years of related experience OR PhD + 1 year of related experience.", 4),
            ("Bachelors +5 years OR Masters +3years of relevant experience OR PhD +0 year of related experience.", 3),
            ("Bachelor's and 2+ years of relevant experience; OR Master's and 1+ year of relevant experience; OR PhD in CS", 1),
            ("Preferred Qualifications\nPython\nMinimum Qualifications\n6+ years of Systems Engineering experience", 6),
            ("Minimum Qualifications\n1+ years of experience\nPreferred Qualifications:\n3+ years of experience in ISP", 1),
            ("Desired Qualifications: 4+ years of experience designing systems", 4),
            ("What You Bring:\n2–4 years in analytics engineering", 2),
            ("3+ years of programming using a modern language\n1+ years of contributing to architecture", 3),
            ("Candidates with 0-2 years of strong hands-on experience", 0),
            ("Four or more years of hands-on experience in software", 4),
            ("What is needed to succeed\n10+ years shipping full-stack products", 10),
            ("At least two years of professional experience", 2),
            ("We've been innovating for 40 years. In less than three years, we grew. Over the next 2-3 years.", None),
        ]:
            self.assertEqual(min_years(text), want, text)


if __name__ == "__main__":
    unittest.main()
