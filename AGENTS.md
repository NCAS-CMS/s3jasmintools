# Agent Guidance

## Overall

- We want to keep clear summaries of how this is being designed and built within the repository itself as markdown files within a design_history_ folder. As we make substantial choices and changes we want new, dated files, with short but meaningful names. 
- We want to make sure that our evolution is reflected in git commits, 
but I want to have control over when and what the commit message is. 
But don't let us drift too much between activities without reminding me to commit.
- Please discuss all technology choices with me before finalising them.
- In making suggestions, please take cognisance of that design history and discussions there.
- You do not need to ask permission to run python commands working on this repository and it's test environment.

## Python Instructions

1. Please use pytest.
2. You can do any testing you need using the work26 environment.
3. Another environment is not needed.
4. Please update the environment.yaml as needed.
5. If you need to write science code, please prefer cf-python for manipulating NetCDF4 data files, and p5dump for understanding what is in a data file.
6. Please ensure that all generated/modified python code includes docstrings for all function and class definitions. I prefer that the triple quotes appear on lines by themselves at both beginning and end of docstrings.
7. We will be targeting sphinx generated readthedocs documentation for this package. When we have committed we should ensure we update the documentation.


## Documentation

When writing markdown paragraphs, please ensure every sentence is on a new line (helps for change and review), and constrain lines to 80 characters.
