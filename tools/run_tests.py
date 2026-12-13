import pathlib,sys,unittest
root=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
suite=unittest.defaultTestLoader.discover(str(root/'tests'))
result=unittest.TextTestRunner(verbosity=2).run(suite)
print('RESULT tests=%d failures=%d errors=%d skipped=%d'%(result.testsRun,len(result.failures),len(result.errors),len(result.skipped)))
raise SystemExit(not result.wasSuccessful())
